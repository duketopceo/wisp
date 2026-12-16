"""System tools: notifications, screenshot, typing, guarded shell, file search."""
import pathlib
import re
import shutil
import subprocess
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from .. import cancel as _cancel
from .. import send as _send
from .. import config
from .. import delivery as _delivery
from .. import gauntlet as _gauntlet
from .. import hypr
from .. import vpointer as _vp
from ..pipeline import hypr_env, notify

_POINTER_CONTEXT = ContextVar("wisp_pointer_context", default=None)


@contextmanager
def pointer_context(*, target=None, user_request: str = ""):
    """Caller-owned provenance, never populated from a tool-call payload.

    Scoped to one dispatch so a grounded element/coordinate instruction
    cannot authorize the next action or leak into a concurrent turn.
    """
    token = _POINTER_CONTEXT.set((target, user_request))
    try:
        yield
    finally:
        _POINTER_CONTEXT.reset(token)


def _human_coordinates(arg: str) -> bool:
    """Narrow literal-coordinate instruction from the trusted caller only."""
    context = _POINTER_CONTEXT.get()
    request = context[1] if context else ""
    if not isinstance(request, str):
        return False
    match = re.fullmatch(
        r"\s*(?:please\s+)?(?:click|tap)\s+(?:at\s+)?"
        r"(-?\d+)\s*,\s*(-?\d+)\s*(@logical)?\s*[.!]?\s*",
        request, re.IGNORECASE)
    chosen = re.fullmatch(r"\s*(-?\d+)\s*,\s*(-?\d+)\s*(@logical)?\s*",
                          arg or "")
    return bool(match and chosen
                and (int(match[1]), int(match[2]), bool(match[3]))
                == (int(chosen[1]), int(chosen[2]), bool(chosen[3])))

# input tools that would seize the real cursor in a way the user can't
# take back cleanly — double-click races the user's own clicks, drag
# holds a button across motion, right/middle buttons are unsupported by
# the virtual-pointer path anyway (docs/research/cua-tool-catalog.md).
# They stay dispatchable but every call returns a legible BLOCKED.
BLOCKED_INPUT = frozenset({
    "drag", "mouse_drag", "move_drag", "left_click_drag",
    "drag_and_drop", "swipe",
    "double_click", "triple_click", "left_double", "right_double",
    "right_click", "right_single", "middle_click", "middle",
    "mouse_down", "mouse_up", "left_mouse_down", "left_mouse_up",
})


def blocked_scope(arg: str) -> str:
    """Desktop-scope real-cursor gestures are disabled (U5): they hold
    or multi-hit the real pointer, which fights the user's own input —
    the legible refusal is the deliverable, not the injection."""
    name = (arg or "").strip().split()[0] or "gesture"
    return (f"BLOCKED ({name}: desktop-scope real-cursor input is "
            "disabled — drags and multi-click gestures would fight "
            "the user for the pointer; use click, scroll, key or "
            "type_text instead)")


def notify_tool(msg: str) -> str:
    notify(msg or "Wisp")
    return "NOTIFIED"


def _log_screen(msg: str) -> None:
    import logging
    logging.getLogger("wisp").info(msg)


def screenshot(arg: str = "", cfg: dict | None = None) -> str:
    out = config.DATA_DIR / "shots"
    out.mkdir(parents=True, exist_ok=True)
    from datetime import datetime
    f = out / f"shot-{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"
    dom_page = (cfg or {}).get("screen", {}).get("dom_page")
    if dom_page:
        return _dom_shot(f, cfg)
    from .. import cua_safety, screen_state
    gone = screen_state.unavailable(cfg)
    if gone:
        screen_state.report_once(gone, _log_screen)
        return screen_state.skip_text(gone)
    screen_state.clear_reported()
    why = cua_safety.capture_blocked(cfg)
    if why:
        return f"SKIP (screenshot skipped: {why})"
    # arg or [screen] output names a single output to capture (grim -o)
    output = ((arg or "").strip()
              or (cfg or {}).get("screen", {}).get("output", ""))
    from .. import platform
    cmd = platform.screenshot_cmd(f, output or None)
    if not cmd:
        return (f"SKIP (no screenshot tool — "
                f"{platform.missing_deps_hint()})")
    try:
        # screencopy can stall forever on a powered-off panel (lid
        # closed) — never let it block the loop
        r = _cancel.run(cmd, capture_output=True, env=hypr_env(),
                           timeout=15)
    except subprocess.TimeoutExpired:
        f.unlink(missing_ok=True)
        return "SKIP (screenshot timed out — output powered off?)"
    if r.returncode == 0 and f.exists():
        _normalize_shot(f, output or None)
        from .. import redact
        why = redact.apply(f, cfg, output=output or None)
        if why:
            f.unlink(missing_ok=True)
            return f"SKIP (screenshot skipped: {why})"
        return f"SHOT {f}"
    return "SKIP (screenshot failed)"


_DOM_SELECTOR = ("button,[id^=dot-],.shape,input,select,textarea,"
                 "#scroller,[onclick],.sq,.mail,.ln,.star,[data-file]")
_DOM_META = f"""
var n=0;
document.querySelectorAll('{_DOM_SELECTOR}').forEach(el=>{{
  var r=el.getBoundingClientRect(); if(r.width<3||r.height<3)return; n++;
}});
return JSON.stringify({{w:innerWidth,h:innerHeight,n}});
"""


def _legend_key(e: dict) -> str:
    """Aimable name for a dom_els entry — real id first, then the
    element's visible label ('utils.py' file rows have no id; a bare
    'div' is useless to click). Label chars that would break the
    'key@(x,y)' parse are stripped."""
    return (e.get("id")
            or re.sub(r"\s+", " ",
                      re.sub(r"[@()\n]+", " ",
                             (e.get("label") or "")).strip()).strip()
            or e.get("tag") or "?")


def _dom_slice(start: int, end: int) -> str:
    return f"""
var els=[];
document.querySelectorAll('{_DOM_SELECTOR}').forEach(el=>{{
  var r=el.getBoundingClientRect(); if(r.width<3||r.height<3)return;
  els.push({{id:el.id,
    label:(el.textContent||el.placeholder||'').trim().slice(0,24),
    tag:el.tagName.toLowerCase(), x:Math.round(r.x),y:Math.round(r.y),
    w:Math.round(r.width),h:Math.round(r.height)}});
}});
return JSON.stringify({{els:els.slice({start},{end})}});
"""


def _dom_shot(path, cfg: dict) -> str:
    """Synthetic screenshot built from DOM element rects — a labeled
    schematic the model can aim at when compositor screencopy is
    unavailable (lid closed / panel off). Image pixels are viewport
    CSS px; cfg.screen.dom_origin holds the viewport's logical origin
    so click mapping stays 1:1."""
    screen = (cfg or {}).get("screen", {})
    import json as _j
    import re as _re
    def _eval(code):
        out = _dom_eval(cfg, code)
        m = _re.search(r"\{.*\}", out, _re.S)
        try:
            return _j.loads(m.group(0)) if m else None
        except _j.JSONDecodeError:
            return None

    meta = _eval(_DOM_META)
    if not meta:
        return "SKIP (dom shot failed)"
    dom = {"w": meta.get("w", 0), "h": meta.get("h", 0), "els": []}
    n = meta.get("n", 0)
    # paginate: a dense page (chess board + apps) overflows the MCP
    # 4k response cap in a single shot
    for s in range(0, n, 40):
        chunk = _eval(_dom_slice(s, s + 40))
        if not chunk:
            return "SKIP (dom shot parse failed)"
        dom["els"].extend(chunk.get("els", []))
    w, h = dom.get("w", 0), dom.get("h", 0)
    if not w or not h:
        return "SKIP (dom shot: empty viewport)"
    # stash a textual legend — the caption reads exact centers so label
    # OCR isn't the weak link. Elements without an id key on their
    # label ('utils.py@(x,y)') so click/fill can name them — a bare
    # tag name is useless to aim at.
    screen["dom_els"] = [
        f"{_legend_key(e)}@({e['x'] + e['w'] // 2},"
        f"{e['y'] + e['h'] // 2})"
        for e in dom.get("els", [])][:90]
    magick = shutil.which("magick")
    if not magick:
        return "SKIP (no magick for dom shot)"
    # build an SVG schematic — one shape per interactive element,
    # labeled with its id so the model can name-check its target
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'width="{w}" height="{h}">'
           f'<rect width="{w}" height="{h}" fill="#0b0b12"/>')
    # set-of-mark grid in the same CSS px space — the model reads the
    # printed coordinates to aim
    for gx in range(100, w, 100):
        svg += (f'<line x1="{gx}" y1="0" x2="{gx}" y2="{h}" '
                f'stroke="rgba(255,80,80,0.35)" stroke-width="1"/>')
    for gy in range(100, h, 100):
        svg += (f'<line x1="0" y1="{gy}" x2="{w}" y2="{gy}" '
                f'stroke="rgba(255,80,80,0.35)" stroke-width="1"/>')
    for gx in range(0, w, 100):
        svg += (f'<text x="{gx + 2}" y="12" fill="rgba(255,80,80,0.9)" '
                f'font-size="12">{gx}</text>')
    for gy in range(0, h, 100):
        svg += (f'<text x="2" y="{gy + 12}" fill="rgba(255,80,80,0.9)" '
                f'font-size="12">{gy}</text>')
    for e in dom.get("els", []):
        x, y, ew, eh = e["x"], e["y"], e["w"], e["h"]
        eid = str(e.get("id", ""))
        if "red" in eid:
            fill = "#ef5350"
        elif "green" in eid:
            fill = "#9ece6a"
        elif "blue" in eid or eid.startswith("dot-"):
            fill = "#7aa2f7"
        else:
            fill = "#24283b"
        cx = x + ew // 2
        cy = y + eh // 2
        # label carries the center coords — pixel-grounding of left-edge
        # elements is unreliable even with a grid, so we print the aim
        # point; the model still has to pick the right element
        label = (eid + " " + str(e.get("label", ""))).strip()
        label = (label.replace("&", "&amp;").replace("<", "&lt;")
                 .replace(">", "&gt;"))[:30]
        coords = f"({cx},{cy})"
        dot = eid.startswith("dot-") or e["tag"] == "circle"
        if e["tag"] == "circle" or eid.startswith("dot-"):
            svg += (f'<circle cx="{cx}" cy="{cy}" r="{min(ew, eh) // 2}"'
                    f' fill="{fill}"/>')
        else:
            svg += (f'<rect x="{x}" y="{y}" width="{ew}" height="{eh}"'
                    f' rx="6" fill="{fill}" stroke="#7aa2f7"/>')
        # two-line label — name above coords — so neighboring labels
        # can't merge; dots get their label below the small circle
        if dot:
            ly = cy + min(ew, eh) // 2 + 10
            svg += (f'<text x="{cx}" y="{ly}" fill="#c0caf5" '
                    f'font-size="11" text-anchor="middle" '
                    f'dominant-baseline="middle">{label}</text>'
                    f'<text x="{cx}" y="{ly + 12}" fill="#f5c97b" '
                    f'font-size="11" text-anchor="middle" '
                    f'dominant-baseline="middle">{coords}</text>')
        else:
            svg += (f'<text x="{cx}" y="{cy - 7}" fill="#c0caf5" '
                    f'font-size="11" text-anchor="middle" '
                    f'dominant-baseline="middle">{label}</text>'
                    f'<text x="{cx}" y="{cy + 8}" fill="#f5c97b" '
                    f'font-size="11" text-anchor="middle" '
                    f'dominant-baseline="middle">{coords}</text>')
        # aim point — a crosshair at the element's true center so the
        # model targets the point, not the label text
        svg += (f'<circle cx="{cx}" cy="{cy}" r="9" fill="none" '
                f'stroke="#ffffff" stroke-width="1.5"/>'
                f'<circle cx="{cx}" cy="{cy}" r="2.5" fill="#ffffff"/>')
    svg += "</svg>"
    svgp = path.with_suffix(".svg")
    svgp.write_text(svg)
    r = _cancel.run([magick, str(svgp), str(path)],
                       capture_output=True, timeout=15)
    svgp.unlink(missing_ok=True)
    if r.returncode != 0 or not path.exists():
        return "SKIP (dom shot rasterize failed)"
    from .. import points
    o = screen.get("dom_origin")
    points.SHOT_ORIGIN = tuple(o) if o else (0, 0)
    return f"SHOT {path}"


# A font for the grid labels, resolved only after a draw fails without
# one: some ImageMagick 7.1.2 builds cannot find a default font, and the
# whole normalize command then exits non-zero. None = not needed yet,
# "" = none to be had.
_GRID_FONT: str | None = None


def _grid_font() -> str:
    """One sans font file from fontconfig, or "" when there is none."""
    try:
        r = subprocess.run(["fc-match", "-f", "%{file}", "sans"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    got = (r.stdout or "").strip() if r.returncode == 0 else ""
    return got if got and pathlib.Path(got).is_file() else ""


def _normalize_shot(path, output: str | None = None,
                    levels: bool = False) -> tuple | None:
    """Resize the shot to its logical size so image pixels == Hyprland
    logical coords, then overlay a labeled 100px grid (set-of-mark
    style) — models localize noticeably better when the coordinate
    space is printed on the image. Providers downscale big images
    server-side to an unknowable size, so feeding raw HiDPI pixels makes
    emitted coords un-mappable; pinning to logical size keeps
    click/move 1:1 regardless. Records the shot's logical origin in
    points.SHOT_ORIGIN so coordinate mapping stays exact for
    single-output captures.

    `levels=True` also writes an 8-bit gray copy of the resized frame,
    before the grid is drawn, in the same magick process, and hands its
    luma counts to `blank.remember`: the blank-frame check then needs no
    second decode and never judges the grid overlay.

    Returns the shot's logical origin (x, y) when the image was
    rewritten to logical size, else None: the caller then holds a raw
    grim canvas, whose pixels are NOT logical."""
    from .. import points
    magick = shutil.which("magick")
    if not magick:
        return None
    mons = points.monitors()
    if output:
        m = next((m for m in mons if m.get("name") == output), None)
        if not m:
            return None
        s = float(m.get("scale", 1) or 1)
        x, y = m.get("x", 0), m.get("y", 0)
        w, h = round(m.get("width", 0) / s), round(m.get("height", 0) / s)
    else:
        x, y, w, h = points.logical_bbox(mons)
    if not w or not h:
        return None
    points.SHOT_ORIGIN = (x, y)
    import os as _os
    import time as _time
    t0 = _time.monotonic()
    in_bytes = in_w = in_h = 0
    try:
        with open(path, "rb") as f:
            head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
            import struct
            in_w, in_h = struct.unpack(">II", head[16:24])
        in_bytes = _os.path.getsize(path)
    except OSError:
        pass
    global _GRID_FONT
    gray = None
    if levels:
        # unique per call: the press-time and inline captures can both
        # be normalizing the same screen.png at once
        gray = f"{path}.{uuid.uuid4().hex}.gray"
    try:
        draw = " ".join(
            [f"line {gx},0 {gx},{h}" for gx in range(100, w, 100)]
            + [f"line 0,{gy} {w},{gy}" for gy in range(100, h, 100)]
            + [f"text {gx + 2},12 '{gx}'" for gx in range(0, w, 100)]
            + [f"text 2,{gy + 12} '{gy}'" for gy in range(0, h, 100)])

        def argv(font: str) -> list:
            # one process: resize (+ pre-grid luma) + grid, then the
            # on-disk PNG (fast zlib) and the model's JPEG from the same
            # pixels, so model_image does not decode the PNG again
            a = [magick, str(path), "-resize", f"{w}x{h}!"]
            if gray:
                a += ["(", "+clone", "-colorspace", "Gray", "-depth", "8",
                      "-write", f"gray:{gray}", "+delete", ")"]
            a += ["-stroke", "rgba(255,80,80,0.45)", "-strokewidth", "1",
                  "-fill", "rgba(255,80,80,0.9)"]
            if font:
                a += ["-font", font]
            return a + ["-pointsize", "12", "-draw", draw,
                        "-define", "png:compression-level=1",
                        "-write", str(path), "-quality", "85",
                        _model_jpeg(path)]
        r = _cancel.run(argv(_GRID_FONT or ""), capture_output=True,
                        timeout=15)
        if r.returncode != 0 and _GRID_FONT is None:
            _GRID_FONT = _grid_font()
            if _GRID_FONT:
                r = _cancel.run(argv(_GRID_FONT), capture_output=True,
                                timeout=15)
                if r.returncode != 0:
                    _GRID_FONT = ""     # the font was not the cause
        if gray and r.returncode == 0:
            _remember_levels(path, gray)
        from .. import trace as _trace
        _trace.emit(_trace.current(), "shot_normalize", "act",
                    {"in": f"{in_w}x{in_h}", "in_kb": in_bytes // 1024,
                     "out": f"{w}x{h}",
                     "out_kb": _os.path.getsize(path) // 1024,
                     "origin": [x, y], "levels": bool(gray),
                     "font_fallback": bool(_GRID_FONT)},
                    ms=round((_time.monotonic() - t0) * 1000))
        return (x, y) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        if gray:
            pathlib.Path(gray).unlink(missing_ok=True)


def _remember_levels(path, gray: str) -> None:
    """Count the pre-grid gray copy into the blank check's cache, only
    when the PNG did not change while it was being counted."""
    from .. import blank
    try:
        before = pathlib.Path(path).stat()
        raw = pathlib.Path(gray).read_bytes()
    except OSError:
        return
    blank.remember(path, blank.gray_levels(raw), before=before)


def _model_jpeg(path) -> str:
    """Where the normalize pass leaves the model's JPEG for `path`."""
    return f"{path}.model.jpg"


def _fresh_model_jpeg(path) -> bytes | None:
    """The normalize pass's JPEG for `path`, consumed once; None when it
    is missing or older than the PNG (the PNG changed after normalize)."""
    import os as _os
    side = _model_jpeg(path)
    try:
        if _os.path.getmtime(side) < _os.path.getmtime(path):
            return None
        data = pathlib.Path(side).read_bytes()
    except OSError:
        return None
    try:
        _os.unlink(side)
    except OSError:
        pass
    return data if data[:2] == b"\xff\xd8" else None


def model_image(path) -> str | None:
    """Screenshot file → data URL for model transport. JPEG q85 when
    magick exists (~7-10x smaller than PNG — click coordinates are
    geometric, lossless pixels buy nothing); PNG passthrough without
    it. The on-disk shot stays PNG for debug."""
    import base64 as _b64
    import os as _os
    import time as _time
    from .. import trace as _trace
    ready = _fresh_model_jpeg(path)
    if ready is not None:
        return "data:image/jpeg;base64," + _b64.b64encode(ready).decode()
    magick = shutil.which("magick")
    if magick:
        tmp = f"{path}.jpg"
        t0 = _time.monotonic()
        try:
            _cancel.run([magick, str(path), "-quality", "85", tmp],
                        capture_output=True, timeout=15)
            jpg = pathlib.Path(tmp).read_bytes()
            _os.unlink(tmp)
            _trace.emit(_trace.current(), "shot_compress", "act",
                        {"png_kb": _os.path.getsize(path) // 1024,
                         "jpeg_kb": len(jpg) // 1024},
                        ms=round((_time.monotonic() - t0) * 1000))
            return ("data:image/jpeg;base64,"
                    + _b64.b64encode(jpg).decode())
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        raw = pathlib.Path(path).read_bytes()
        mime = "image/jpeg" if raw[:2] == b"\xff\xd8" \
            else "image/png"
        return f"data:{mime};base64," + _b64.b64encode(raw).decode()
    except OSError:
        return None


def _dom_eval(cfg: dict, code: str) -> str:
    """Evaluate JS on the configured DOM page; returns the returned
    string value or an error description."""
    import json as _j
    import re as _re
    from . import mcpclient
    # CDP backend (sandboxed chromium, e.g. a CubeVM guest) — a connected
    # cdpx.Page rides on cfg["screen"]["dom_cdp_page"]; otherwise neo.
    cdp_page = (cfg or {}).get("screen", {}).get("dom_cdp_page")
    if cdp_page is not None:
        try:
            return cdp_page.evaluate(code)
        except Exception as e:
            return f"CDP_ERR ({e})"
    page = cfg.get("screen", {}).get("dom_page")
    out = mcpclient.call(
        'browseros-neo evaluate '
        + _j.dumps({"page": page, "code": code}), cfg)
    m = _re.search(r"nonce=\w+ origin=[^\]]*\]", out)
    body = out[m.end():].strip() if m else out
    if body.startswith("Untrusted page content"):
        body = body.split("\n", 1)[-1].strip()
    body = body.split("[END_UNTRUSTED")[0].strip()
    if body.startswith('"') and body.endswith('"'):
        try:
            body = _j.loads(body)
        except Exception:
            pass
    return body


def type_text(text: str, cfg: dict | None = None) -> str:
    # gauntlet runs: the sandbox identity check, run again right before
    # the keystroke (focus can move after the policy gate)
    from .. import gauntlet
    refused = gauntlet.keystroke_guard(cfg or {})
    if refused:
        return refused
    # typing never moves the pointer — wtype/ydotool type at the
    # focused surface, the DOM path sets values over JS
    _delivery.note("background")
    if not text:
        return "SKIP (nothing to type)"
    if (cfg or {}).get("screen", {}).get("dom_page"):
        esc = text.replace("\\", "\\\\").replace("'", "\\'")
        r = _dom_eval(cfg, (
            "var el=document.activeElement;"
            "if(!el||!(el.tagName==='INPUT'||el.tagName==='TEXTAREA'))"
            "return 'miss:no-focus';"
            # number/date inputs mean 'set', not insert (appending
            # makes '13.5' of '3.5' onto '1'); modern Chrome no longer
            # throws on selectionStart for these, so detect by type
            "var types={number:1,date:1,range:1,time:1,month:1,"
            "week:1,'datetime-local':1,color:1};"
            "var s=0,e=0,replace=!!types[el.type];"
            "if(!replace){try{s=el.selectionStart||0;"
            "e=el.selectionEnd||0}catch(x){replace=true;}}"
            "el.value=(replace?'':el.value.slice(0,s))+'%s'"
            "+(replace?'':el.value.slice(e));"
            "var p=s+%d;try{el.selectionStart=el.selectionEnd=p}"
            "catch(x){}"
            "el.dispatchEvent(new Event('input',{bubbles:true}));"
            "el.dispatchEvent(new Event('change',{bubbles:true}));"
            "return 'typed:'+el.id" % (esc, len(text))))
        return ("TYPED" if r.startswith("typed:")
                else f"SKIP ({r[:60]})")
    from .. import platform
    iso = _vp.is_isolated(cfg)
    try:
        cmd = platform.type_text_cmd(isolated=iso)
        env = _vp.isolated_env() if iso else hypr_env()
    except _vp.UinputRefused as e:
        return f"REFUSED ({e})"
    if iso and cmd and cmd[0] == "wtype":
        cmd = cmd[:1] + _ISO_RELEASE + cmd[1:]
    if not cmd:
        return (f"SKIP (no typer — {platform.missing_deps_hint()})")
    # the text goes on stdin, not argv: other local accounts can read argv.
    # wtype's keymap reaches the Wisp submap: its keycode matches the Esc
    # bind and every typed string interrupted the turn (isolated run, then
    # the live gauntlet: browser-open-page CANCELLED (user) after type_text),
    # so the submap steps aside as it does for a `key` step.
    from .. import keys as _keys
    with _keys.suspended():
        out = _send.send(_cancel.run, cmd, input=text.encode("utf-8"),
                        capture_output=True, env=env)
        if not out.sent:
            return "STOPPED (stopped_before_send)"
        r = out.value
    return "TYPED" if r.returncode == 0 else "SKIP (typer failed)"


_KEYCODES = {"esc": 1, "enter": 28, "tab": 15, "space": 57,
             "backspace": 14, "up": 103, "down": 108, "left": 105,
             "right": 106, "pageup": 104, "pagedown": 109,
             "home": 102, "end": 107, "delete": 111, "insert": 110,
             "minus": 12, "equal": 13,    # zoom chords (instant grammar)
             # linux/input-event-codes.h: KEY_F1..F10 = 59..68,
             # KEY_F11 = 87, KEY_F12 = 88 (F2 renames in file managers)
             **{f"f{i}": 58 + i for i in range(1, 11)},
             "f11": 87, "f12": 88}
_MODS = {"ctrl": 29, "control": 29, "shift": 42, "alt": 56,
         "super": 125, "meta": 125, "cmd": 125}
# evdev letter/digit codes for chords like 'ctrl+v' (dictation paste):
# linux/input-event-codes.h — KEY_Q..P = 16..25, KEY_A..L = 30..38,
# KEY_Z..M = 44..50 (the codes follow qwerty order, not alphabetical)
_LETTERCODES = {c: k for c, k in zip(
    "qwertyuiopasdfghjklzxcvbnm",
    (16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 30, 31, 32, 33, 34,
     35, 36, 37, 38, 44, 45, 46, 47, 48, 49, 50))}
_DIGITCODES = {str(d): c for d, c in enumerate(
    (11, 2, 3, 4, 5, 6, 7, 8, 9, 10))}      # '0'->11, '1'->2 ...


def _chord(name: str) -> list | None:
    """'ctrl+shift+v' -> ydotool key seq [mods down, key down, key up,
    mods up]; None when any part is unmappable."""
    parts = name.split("+")
    if len(parts) < 2:
        return None
    mods = [_MODS.get(p) for p in parts[:-1]]
    if any(c is None for c in mods):
        return None
    last = parts[-1]
    code = _KEYCODES.get(last) or _LETTERCODES.get(last) \
        or _DIGITCODES.get(last)
    if code is None:
        return None
    return [f"{c}:1" for c in mods] + [f"{code}:1", f"{code}:0"] \
        + [f"{c}:0" for c in reversed(mods)]


# wtype spellings (XKB keysyms / modifier names) for the isolated run,
# where ydotool's uinput codes are refused
_WTYPE_KEYS = {"esc": "Escape", "enter": "Return", "tab": "Tab",
               "space": "space", "backspace": "BackSpace", "up": "Up",
               "down": "Down", "left": "Left", "right": "Right",
               "pageup": "Prior", "pagedown": "Next", "home": "Home",
               "minus": "minus", "equal": "equal",
               "end": "End", "delete": "Delete", "insert": "Insert",
               **{f"f{i}": f"F{i}" for i in range(1, 13)}}
_WTYPE_MODS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift",
               "alt": "alt", "super": "logo", "meta": "logo",
               "cmd": "logo"}


# The nested instance is a client of the live compositor: the owner's
# own Super presses can reach its seat without the release, and foot then
# reads Return as ESC[27;9;13~ (gauntlet 20261110-032017). Isolated wtype
# calls release every modifier first; releasing an unpressed one is a no-op.
_ISO_RELEASE = ["-m", "logo", "-m", "ctrl", "-m", "alt", "-m", "shift"]


def _wtype_argv(name: str) -> list | None:
    """argv for a bare key or 'ctrl+shift+v' chord via wtype, or None
    when a part is unmappable."""
    parts = name.split("+")
    mods = [_WTYPE_MODS.get(p) for p in parts[:-1]]
    if any(m is None for m in mods):
        return None
    last = parts[-1]
    k = _WTYPE_KEYS.get(last) or (last if len(last) == 1
                                  and last.isalnum() else None)
    if k is None:
        return None
    argv = ["wtype"]
    for m in mods:
        argv += ["-M", m]
    argv += ["-k", k]
    for m in reversed(mods):
        argv += ["-m", m]
    return argv


_HYPR_MODS = {"ctrl": "CTRL", "control": "CTRL", "shift": "SHIFT",
              "alt": "ALT", "super": "SUPER", "meta": "SUPER",
              "cmd": "SUPER"}


def _hypr_chord(name: str):
    """('CTRL SHIFT', 'N') for a modifier chord, None for a bare key or an
    unmappable part. Letters go upper-case, named keys use their keysym
    names (Up, F5, Return)."""
    parts = name.split("+")
    if len(parts) < 2:
        return None
    mods = [_HYPR_MODS.get(p) for p in parts[:-1]]
    if any(m is None for m in mods):
        return None
    last = parts[-1]
    k = _WTYPE_KEYS.get(last) or (last.upper() if len(last) == 1
                                  and last.isalnum() else None)
    return (" ".join(mods), k) if k else None


def _iso_chord(name: str) -> bool:
    """A chord through the isolated instance's own keymap. wtype's
    one-level keymap cannot deliver Shift+letter chords that GTK
    recognises (Nautilus ctrl+shift+n opened search, not New Folder)."""
    ch = _hypr_chord(name)
    if ch is None:
        return False
    mods, k = ch
    if not hypr.run_lua(hypr.LuaCmd(hypr.send_key_state(mods, k, "down"))):
        return False
    time.sleep(0.05)
    hypr.run_lua(hypr.LuaCmd(hypr.send_key_state(mods, k, "up")))
    return True


def _iso_key(name: str) -> str:
    """Key press for an isolated run: a chord through the instance's
    compositor, else wtype on the instance socket only."""
    from .. import platform
    if "+" in name:
        from .. import keys as _keys
        with _keys.suspended():
            if _iso_chord(name):
                return "KEY"
    try:
        if not platform._which("wtype"):
            _vp.refuse("a key press without wtype (no ydotool fallback)")
        env = _vp.isolated_env()
    except _vp.UinputRefused as e:
        return f"REFUSED ({e})"
    argv = _wtype_argv(name)
    if argv is None:
        return f"SKIP (unknown key {name!r})"
    argv = argv[:1] + _ISO_RELEASE + argv[1:]
    from .. import keys as _keys
    with _keys.suspended():
        out = _send.send(_cancel.run, argv, capture_output=True, env=env)
        if not out.sent:
            return "STOPPED (stopped_before_send)"
        r = out.value
    return "KEY" if r.returncode == 0 else "SKIP (wtype key failed)"


def key(arg: str, cfg: dict | None = None) -> str:
    """Press a named key — 'enter', 'tab', 'down', 'pagedown', 'ctrl+v',
    'ctrl+shift+t' (modifier chords are ydotool-only, never DOM)."""
    from .. import gauntlet
    refused = gauntlet.keystroke_guard(cfg or {}, arg)
    if refused:
        return refused
    _delivery.note("background")   # key events ride the keyboard path
    name = (arg or "").strip().lower().replace(" ", "")
    name = {"return": "enter", "escape": "esc", "pgdn": "pagedown",
            "pgup": "pageup", "arrowdown": "down",
            "arrowup": "up", "del": "delete"}.get(name, name)
    if "+" in name:
        seq = _chord(name)
        if seq is None:
            return f"SKIP (unknown chord {name!r})"
        if (cfg or {}).get("screen", {}).get("dom_page"):
            return "SKIP (key chords are ydotool-only, not dom)"
        if _vp.is_isolated(cfg):
            return _iso_key(name)
        from .. import keys as _keys
        with _keys.suspended():  # the Wisp submap must not eat the chord
            out = _send.send(_cancel.run, ["ydotool", "key", *seq],
                            capture_output=True, env=hypr_env())
            if not out.sent:
                return "STOPPED (stopped_before_send)"
            r = out.value
        return "KEY" if r.returncode == 0 else "SKIP (ydotool key failed)"
    if (cfg or {}).get("screen", {}).get("dom_page"):
        r = _dom_eval(cfg, (
            "var el=document.activeElement||document.body;"
            "for(var t of ['keydown','keypress','keyup'])"
            "el.dispatchEvent(new KeyboardEvent(t,{key:'%s',"
            "bubbles:true}));"
            "if(el.tagName==='SELECT'){"
            "var k='%s';"
            "if(k==='down'||k==='up'){"
            "el.selectedIndex=Math.max(0,Math.min(el.options.length-1,"
            "el.selectedIndex+(k==='down'?1:-1)));"
            "el.dispatchEvent(new Event('change',{bubbles:true}));}"
            "else if(k==='enter')"
            "el.dispatchEvent(new Event('change',{bubbles:true}));}"
            "return 'key:'+(el.id||el.tagName)+"
            "(el.tagName==='SELECT'?'='+el.value:'')"
            % (name, name)))
        return (f"KEY {r[4:]}" if r.startswith("key:")
                else f"SKIP ({r[:60]})")
    code = _KEYCODES.get(name)
    if code is None:
        return f"SKIP (unknown key {name!r})"
    if _vp.is_isolated(cfg):
        return _iso_key(name)
    from .. import keys as _keys
    with _keys.suspended():  # the Wisp submap must not eat the agent's key
        out = _send.send(_cancel.run, ["ydotool", "key", f"{code}:1", f"{code}:0"],
                        capture_output=True, env=hypr_env())
        if not out.sent:
            return "STOPPED (stopped_before_send)"
        r = out.value
    return "KEY" if r.returncode == 0 else "SKIP (ydotool key failed)"


def fill(arg: str, cfg: dict | None = None) -> str:
    """Set a field's value in one step — 'field-id value'. DOM mode
    only: selects pick the matching option; inputs get value +
    input/change events. This is the primitive a real form fill is —
    click+select-all+type compressed, no focus race."""
    _delivery.note("background")   # DOM-only tool — pure JS dispatch
    if not (cfg or {}).get("screen", {}).get("dom_page"):
        return "SKIP (fill is dom-mode only — click then type_text)"
    arg = (arg or "").strip()
    if "=" in arg:
        target, _, val = arg.partition("=")
    else:
        parts = arg.split(None, 1)
        if len(parts) < 2:
            return "SKIP (fill needs 'field value')"
        target, val = parts
    target = target.strip().strip("'\"")
    val = val.strip().strip("'\"")
    import json as _j
    js_t = _j.dumps(target)          # JS string literal, newline-safe
    js_v = _j.dumps(val)
    js_vl = _j.dumps(val.lower())
    code = (
        "var el=document.getElementById(%s)"
        "||document.querySelector('[name='+%s+']');"
        "if(!el){var cs=document.querySelectorAll('input,select,textarea');"
        "for(var i=0;i<cs.length;i++){var c=cs[i];"
        "if((c.id||'').indexOf(%s)>=0){el=c;break}}}"
        "if(!el)return 'miss:no-el';"
        "if(el.tagName==='SELECT'){"
        "var opts=el.options,found=-1;"
        # exact value/label match wins over substring — 'New York'
        # must not steal a fill meant for 'New York City'
        "for(var i=0;i<opts.length;i++){"
        "if(opts[i].value===%s||opts[i].text===%s"
        "||opts[i].text.toLowerCase()===%s){found=i;break}}"
        "if(found<0){for(var i=0;i<opts.length;i++){"
        "var ot=opts[i].text.toLowerCase();"
        "if(ot.indexOf(%s)>=0){found=i;break}}}"
        "if(found<0){var names=[],sug='';for(var i=0;i<opts.length;i++){"
        "var ov=opts[i].value||opts[i].text;names.push(ov);"
        # the arg containing an option (e.g. 'n-texture-file' for
        # 'texture') is the common aim-miss — name the retry value;
        # check value AND label ('us' vs 'United States')
        "var ol=(ov||'').toLowerCase(),"
        "tl=(opts[i].text||'').toLowerCase();"
        "if(ol&&ol.length>1&&%s.indexOf(ol)>=0)sug=ov;"
        "else if(!sug&&tl.length>1&&%s.indexOf(tl)>=0)sug=ov}"
        # suggestion FIRST — the options list can overflow the 60-char
        # SKIP truncation and silently eat the hint
        "return 'miss:no-option'+(sug?' — try \\''+sug+'\\'':'')"
        "+' options['+names.join('|')+']';}"
        "el.selectedIndex=found;"
        "}else{"
        "el.value=%s;"
        "}"
        "el.dispatchEvent(new Event('input',{bubbles:true}));"
        "el.dispatchEvent(new Event('change',{bubbles:true}));"
        "return 'filled:'+(el.id||el.tagName)+'='+el.value"
        % (js_t, js_t, js_t, js_v, js_v, js_vl, js_vl, js_vl, js_vl,
           js_v))
    r = _dom_eval(cfg, code)
    return (f"FILLED {r[7:]}" if r.startswith("filled:")
            else f"SKIP ({r[:60]})")


def scroll(arg: str, cfg: dict | None = None) -> str:
    """Scroll — 'down'/'up'/'down 400' (px/wheel units)."""
    _delivery.note("background")   # wheel axis events never move the pointer
    parts = (arg or "down").split()
    up = parts[0].lower() in ("up", "-")
    bottom = parts[0].lower() in ("bottom", "end") \
        or (len(parts) > 1 and parts[1].lower() in ("bottom", "end"))
    top = parts[0].lower() in ("top", "home")
    try:
        amt = abs(int(parts[1])) if len(parts) > 1 \
            and parts[1].isdigit() else 720
    except ValueError:
        amt = 720
    if (cfg or {}).get("screen", {}).get("dom_page"):
        if bottom:
            delta = "best.scrollTop=best.scrollHeight"
            wd = "99999"
        elif top:
            delta = "best.scrollTop=0"
            wd = "-99999"
        else:
            delta = "best.scrollTop+=%d" % (-amt if up else amt)
            wd = str(-amt if up else amt)
        r = _dom_eval(cfg, (
            "var best=null,bs=0;"
            "document.querySelectorAll('*').forEach(function(el){"
            "if(el===document.documentElement||el===document.body)return;"
            "var sh=el.scrollHeight-el.clientHeight;"
            "if(sh>10&&el.clientWidth>0){"
            "var s=el.clientWidth*el.clientHeight;"
            "if(s>bs){bs=s;best=el}}});"
            "if(!best)best=document.scrollingElement||"
            "document.documentElement;"
            "%s;"
            "best.dispatchEvent(new Event('scroll'));"
            "best.dispatchEvent(new WheelEvent('wheel',"
            "{deltaY:%s,bubbles:true}));"
            "return 'scroll:'+(best.id||best.tagName)+'@'+best.scrollTop"
            % (delta, wd)))
        return (f"SCROLLED {r[7:]}" if r.startswith("scroll:")
                else f"SKIP ({r[:60]})")
    if bottom:
        amt = 7200
    elif top:
        amt, up = 7200, True
    if _vp.is_isolated(cfg):
        try:
            _vp.scroll(dy=-amt if up else amt, env=_vp.isolated_env())
        except _vp.UinputRefused as e:
            return f"REFUSED ({e})"
        except _vp.VPointerError as e:
            return f"SKIP (isolated scroll failed: {e})"
        return "SCROLLED"
    r = _cancel.run(
        ["ydotool", "mousemove", "--wheel",
         "-y", str(-amt if up else amt)],
        capture_output=True, env=hypr_env())
    return ("SCROLLED" if r.returncode == 0
            else "SKIP (ydotool wheel failed)")


def shell(cmd: str) -> str:
    """Guarded shell — denylist is enforced in tools.run upstream; this
    executes via the user's shell and captures a bounded result."""
    if not cmd:
        return "SKIP (empty command)"
    r = _cancel.run(cmd, shell=True, capture_output=True, text=True,
                       timeout=60, env=hypr_env())
    out = (r.stdout or r.stderr).strip()[:200]
    return f"SHELL rc={r.returncode} {out}"


def search_files(pattern: str) -> str:
    """Name-based file search under ~, bounded to 10 hits."""
    if not pattern:
        return "SKIP (empty pattern)"
    hits = []
    try:
        for p in pathlib.Path(config.HOME).glob(f"**/*{pattern}*"):
            if len(hits) >= 10:
                break
            if ".git" in p.parts or p.is_dir() and p.name.startswith("."):
                continue
            hits.append(str(p))
    except OSError:
        pass
    if not hits:
        return f"SKIP (no files matching {pattern!r})"
    return "FOUND " + ", ".join(hits)


_XY = None  # compiled lazily


def _parse_xy(arg: str):
    """'x,y' (screenshot pixels) or 'x,y@logical' → logical (x, y)."""
    global _XY
    import re
    if _XY is None:
        _XY = re.compile(r"^\s*(-?\d+)\s*,\s*(-?\d+)\s*(@logical)?\s*$")
    m = _XY.match(arg or "")
    if not m:
        return None
    x, y = int(m.group(1)), int(m.group(2))
    if m.group(3):
        return x, y
    from .. import points
    mons = points.monitors()
    if points.img_space_is_logical():
        pts = points.canvas_to_logical([{"x": x, "y": y}], mons)
    else:
        pts = points.to_logical([{"x": x, "y": y}], mons)
    return pts[0]["x"], pts[0]["y"]


def _resolve_target(arg: str, cfg: dict | None = None):
    """Resolve 'x,y', 'x,y@logical', or a natural-language element via the
    W13 grounding adapter."""
    xy = _parse_xy(arg)
    if xy is not None:
        from .. import grounding
        context = _POINTER_CONTEXT.get()
        target = context[0] if context else None
        if isinstance(target, grounding.Target) \
                and target.frame in ("global", "logical") \
                and (target.x, target.y) == xy:
            return target
        return grounding.Target(*xy, "global", 1.0, "model")
    # name -> grounding adapter chain (a11y / UI-TARS / Jev). Returns
    # compositor-global (== logical) coords; a low-confidence or missing
    # target resolves to None and is never clicked.
    try:
        from .. import grounding
        return grounding.ground_target(arg, cfg)
    except grounding.GroundRefused:
        return None
    except Exception as e:
        from .. import cancel
        if isinstance(e, cancel.Cancelled):
            raise
        return None


def _resolve_target_xy(arg: str, cfg: dict | None = None):
    """Read-only coordinate adapter; mutation keeps the entire Target."""
    target = _resolve_target(arg, cfg)
    return (target.x, target.y) if target is not None else None


def _run_cmds(cmds: list) -> bool:
    for c in cmds:
        try:
            r = _cancel.run(c, capture_output=True, env=hypr_env(),
                            timeout=10)
        except (OSError, subprocess.SubprocessError):
            return False
        if r.returncode != 0:
            return False
    return True


def _move_fallback(x: int, y: int, cfg: dict | None) -> bool:
    """cua move failed: hypr eval (if on Hyprland), then the next
    backend in auto order (hyprcursor -> ydotool -> wlrctl)."""
    from .. import platform
    if platform.uses_hypr() and hypr.run_lua(hypr.cursor_move(x, y)):
        return True
    nxt = platform.pointer_backend(cfg, exclude=("cua",))
    return bool(nxt) and _run_cmds(
        platform.pointer_cmds(x, y, nxt, click=False))


# click-by-id: legend ids are 'el.id || el.tagName' with substring
# matching — replicate that lookup, scrollIntoView so off-viewport
# elements land, then dispatch. Args: (want_json, _DOM_SELECTOR).
_CLICK_ID_JS = """
var want=%s;
if(!want)return 'miss:no-el';
var el=document.getElementById(want);
if(!el){
  var cs=document.querySelectorAll('%s');
  for(var i=0;i<cs.length;i++){var c=cs[i];
    if(c.id===want||c.tagName.toLowerCase()===want
       ||(c.id||'').indexOf(want)>=0
       ||(c.textContent||'').trim().slice(0,24).toLowerCase()
           ===want.toLowerCase()){el=c;break}}
}
if(!el)return 'miss:no-el';
el.scrollIntoView({block:'center',inline:'center'});
var cr=el.getBoundingClientRect();
el.dispatchEvent(new MouseEvent('click',{bubbles:true,
  clientX:cr.x+cr.width/2,clientY:cr.y+cr.height/2}));
try{el.focus()}catch(e){}
var r='hit:'+(el.id||el.tagName);
if(el.tagName==='SELECT'){
  var o=[];for(var i=0;i<el.options.length;i++)
    o.push((i===el.selectedIndex?'*':'')+el.options[i].text);
  r+=' options['+o.join('|')+'] — key down/up + enter,'
     +' or fill \\''+el.id+' <option>\\'';
}
return r
"""


def cfg_snap(cfg: dict | None) -> bool:
    """[pointer] snap (default on): move a pixel click to its element's
    centre. Off turns the snap off, never the click contract."""
    return bool(((cfg or {}).get("pointer") or {}).get("snap", True))


def _pointer(arg: str, cfg: dict | None, do_click: bool) -> str:
    """click/move shared core. Returns 'GUIDE(x,y) label' when the
    pointer is user-driven (mode=guide or no backend) — the act loop
    publishes the ghost cursor and treats it as a handoff, not a
    failure."""
    # DOM mode: arg is viewport CSS px straight off the schematic shot —
    # skip screenshot-space conversion entirely (no compositor needed;
    # works with the lid closed / panel powered off)
    dom_page = (cfg or {}).get("screen", {}).get("dom_page")
    if dom_page:
        _delivery.note("background")   # JS dispatch — no pointer at all
        import re as _re
        m = _re.match(r"^\s*(-?\d+)\s*,\s*(-?\d+)", arg or "")
        if not m:
            # element-name args dispatch by id directly — legend
            # coords are viewport-space and go stale under scroll
            # (off-viewport elements hit elementFromPoint=null). Direct
            # dispatch scrolls into view first: deterministic.
            want = (arg or "").strip().strip("'\"")
            if not do_click:
                legend = (cfg or {}).get("screen",
                                        {}).get("dom_els") or []
                for e in legend:
                    eid, _, coords = e.partition("@")
                    if eid == want or want in eid:
                        mm = _re.match(r"\((\d+),(\d+)\)", coords)
                        if mm:
                            return (f"MOVED({mm.group(1)},{mm.group(2)})")
                return "FAIL (arg must be 'x,y' or a known element id)"
            import json as _j
            out = _dom_eval(
                cfg, _CLICK_ID_JS % (_j.dumps(want), _DOM_SELECTOR))
            hm = _re.search(r"hit:([^\n]+)", out)
            if hm:
                return f"CLICKED {hm.group(1).strip()}"
            return f"SKIP ({out[:60]})"
        cx, cy = int(m.group(1)), int(m.group(2))
        if not do_click:
            return f"MOVED({cx},{cy})"
        code = ("var el=document.elementFromPoint(%d,%d);"
                "if(!el)return 'miss:empty';"
                "el.dispatchEvent(new MouseEvent('click',"
                "{clientX:%d,clientY:%d,bubbles:true}));"
                "try{el.focus()}catch(e){}"
                "var r='hit:'+(el.id||el.tagName);"
                "if(el.tagName==='SELECT'){"
                "var o=[];for(var i=0;i<el.options.length;i++)"
                "o.push((i===el.selectedIndex?'*':'')+el.options[i].text);"
                "r+=' options['+o.join('|')+'] — key down/up + enter,"
                " or fill \\''+el.id+' <option>\\'';}"
                "return r"
                % (cx, cy, cx, cy))
        out = _dom_eval(cfg, code)
        import re as _re
        hm = _re.search(r"hit:([^\n]+)", out)
        return (f"CLICKED {hm.group(1).strip()}" if hm
                else f"SKIP ({out[:60]})")
    target = _resolve_target(arg, cfg)
    if target is None:
        return f"FAIL (could not resolve coordinates or ground target {arg!r})"
    if do_click and cfg_snap(cfg):
        from .. import grounding as _g
        target = _g.snap_target(target, cfg)
    x, y = target.x, target.y
    from .. import platform, points
    mons = points.monitors()
    if not points.on_screen(x, y, mons):
        # a coordinate from the wrong space (or invented) maps to no
        # monitor: driving it clicks nothing, and the loop reads the
        # click as done. Refuse so the model re-aims from the screenshot.
        bx, by, bw, bh = points.logical_bbox(mons)
        return (f"FAIL ({x},{y} is off every screen (screen spans "
                f"{bx},{by} to {bx + bw},{by + bh}); re-aim from the "
                "latest screenshot)")
    mode = (cfg or {}).get("pointer", {}).get("mode", "guide")
    op = "click" if do_click else "move"
    # [cua] delivery picks the backend (auto order, pointer-escalation
    # for `pointer`, real-pointer refusal for `background`); a DOM page
    # already returned above — everything below is a compositor op
    backend = _delivery.resolve_backend(cfg, op) if mode in ("drive", "auto") \
        else None
    if backend:
        # a gauntlet click executes only on a registered sandbox window
        # (the hit test below is off for gauntlet runs, so this is the
        # fail-closed replacement; menu cases register none and refuse)
        if do_click:
            refused = _gauntlet.click_guard(cfg or {}, x, y)
            if refused:
                return refused
        # the hit test needs the control/a11y providers, and an isolated
        # session has neither (cua is bound to the live compositor); no
        # evidence is not "no element", so the guard stays off there. The
        # same holds for a gauntlet run on the live session: the sandbox
        # apps expose no controls, and the click is already confined to a
        # sandbox window (wisp.gauntlet). Owner use keeps the guard.
        if (do_click and not target.element_backed
                and not _human_coordinates(arg)
                and not _vp.is_isolated(cfg)
                and not _gauntlet.is_gauntlet(cfg)):
            from .. import grounding
            # a snapped click is judged at the point the model chose: the
            # snap moved it, but moving it is not evidence
            sf = getattr(target, "snapped_from", None)
            ex, ey = sf if isinstance(sf, tuple) else (x, y)
            if grounding.target_at_point(ex, ey, cfg) is None \
                    and not grounding.pixel_grounded_ok(target, cfg):
                return ("REFUSED (no element at model-chosen coordinates; "
                        "re-observe or name the target)")
        # pointer.Registry owns precedence: a move falls through the
        # chain, a failed click is NOT retried elsewhere (double-click
        # risk) and the act loop re-observes instead.
        from .. import pointer
        reg = pointer.Registry(cfg)
        out = (reg.click if do_click else reg.move)(x, y, backend=backend)
        _delivery.note(out.delivery
                       or _delivery.backend_delivery(
                           out.backend or backend, op))
        if not out.ok:
            return f"SKIP ({op} failed via {out.backend or backend})"
        return f"{'CLICKED' if do_click else 'MOVED'}({x},{y})"
    if _vp.is_isolated(cfg) and mode in ("drive", "auto"):
        # an isolated run never degrades to guide: there is no human to
        # click, and falling back to a live-seat injector is refused
        return ("REFUSED (isolated session: no instance-scoped pointer "
                "backend is available; the virtual pointer needs the "
                "instance's WAYLAND_DISPLAY)")
    # guide mode — ghost cursor carries the intent, the user clicks
    verb = "GUIDE" if do_click else "MOVE-GUIDE"
    _delivery.note("guide")
    if mode != "guide":
        raw = platform.pointer_backend(cfg)
        reason = " (background delivery only)" \
            if raw and _delivery.mode(cfg) == "background" \
            and _delivery.backend_delivery(raw, op) == "pointer" \
            else " (no pointer backend)"
    else:
        reason = ""
    return f"{verb}({x},{y}){reason}"


def click(arg: str, cfg: dict | None = None) -> str:
    return _pointer(arg, cfg, True)


def move(arg: str, cfg: dict | None = None) -> str:
    return _pointer(arg, cfg, False)


def ground(arg: str, cfg: dict | None = None) -> str:
    """Locate on-screen element center using decision-agent grounding."""
    xy = _resolve_target_xy(arg, cfg)
    if xy is None:
        return f"FAIL (could not ground target {arg!r})"
    return f"GROUNDED({xy[0]},{xy[1]})"


_CODEGRAPH_TOOLS = frozenset({
    "search_graph", "trace_path", "get_code_snippet", "query_graph",
    "get_architecture", "search_code", "detect_changes", "list_projects",
})

_CBM_BIN = "codebase-memory-mcp"


def codegraph(arg: str) -> str:
    """Read-only query against a repo's CBM code-graph index.
    arg: '<cbm-tool> <json-args>' — e.g.
    'search_graph {"project":"wisp","query":"State"}'."""
    parts = (arg or "").split(None, 1)
    if len(parts) < 2 or parts[0] not in _CODEGRAPH_TOOLS:
        return ("FAIL (usage: codegraph '<tool> <json-args>' — tools: "
                + ", ".join(sorted(_CODEGRAPH_TOOLS)) + ")")
    import json as _json
    try:
        _json.loads(parts[1])
    except _json.JSONDecodeError:
        return "FAIL (args must be a JSON object, e.g. {\"project\":..})"
    if shutil.which(_CBM_BIN) is None:
        return ("SKIP (codebase-memory-mcp not installed — "
                "no code-graph index available)")
    try:
        r = _cancel.run(
            [_CBM_BIN, "cli", "--quiet", "--json", parts[0], parts[1]],
            capture_output=True, text=True, timeout=30)
    except subprocess.SubprocessError as e:
        return f"SKIP (codegraph failed: {e})"
    out = (r.stdout or r.stderr).strip()
    return ("GRAPH " + out[:1500]) if out else f"SKIP (rc={r.returncode})"
