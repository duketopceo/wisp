"""
UI grounding adapter (W13, backend U12): target name -> screen point.

Extends the Decision-Agent grounding engine (#77: Clef/Jev `noul`
probabilistic centering, kept below as the vision-LLM fallback) into a
provider chain with one typed result:

    control app control channel `ui.elements` (FilmCraft first; exact,
            no pixels — wisp/control.py, U3/KTD3)
    a11y    cua `get_window_state` element tree (exact, no pixels)
    uitars  local UI-TARS on llama-server 127.0.0.1:8081 (loopback only)
    jev     #77's noul patch grounding (existing default; slow fallback)

`ground_target()` returns a `Target(x, y, frame, confidence, source)`
whose frame is always compositor-global (== Hyprland logical px), or
raises `GroundRefused`. A candidate under `[ground] min_confidence`
triggers exactly one re-observe (fresh capture, whole chain again); if
that is still low the target is refused: a low-confidence point is
never clicked. Provider failures are contained: a provider returns None
(malformed / not found), raises `Skip` (not applicable) or
`ProviderDown` (unreachable), and nothing else reaches the caller.

Frames: `shot` = grim canvas pixels (scale = max monitor scale, origin =
layout bbox, or one monitor for a single-output capture); `canvas` =
normalised logical image + origin; `global`/`logical` = identity.
"""
from __future__ import annotations

import base64
import dataclasses
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Tuple

from . import config

try:
    from PIL import Image
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False


# ---------------------------------------------------------------- types

class GroundRefused(Exception):
    """Grounding gave no clickable target. `code` is a closed U7 code
    (ground_failed | ground_down); `reason` is not_found | low_confidence
    | all_down | no_capture | empty."""

    def __init__(self, code: str, reason: str = "", detail: str = ""):
        self.code, self.reason, self.detail = code, reason, detail
        super().__init__(f"{code}: {reason} {detail}".strip())


class ProviderDown(Exception):
    """A provider's backend is unreachable."""


class Skip(Exception):
    """A provider does not apply here (not configured / not available)."""


@dataclasses.dataclass
class Candidate:
    x: float
    y: float
    confidence: float
    source: str
    frame: str = "shot"
    size: tuple | None = None      # (w, h) of the image the model saw
    label: str = ""
    window: str = ""
    rect: tuple | None = None      # element bounds (x,y,w,h) in `frame`


@dataclasses.dataclass(frozen=True)
class Target:
    x: int
    y: int
    frame: str
    confidence: float
    source: str
    label: str = ""
    window: str = ""
    rect: tuple | None = None      # element bounds (x,y,w,h) in `frame`
    snapped: bool = False          # (x, y) was moved by snap_target
    snapped_from: tuple | None = None   # the point before the snap

    @property
    def element_backed(self) -> bool:
        """Only observed control/tree bounds count, not a model's label."""
        return self.frame in ("global", "logical") \
            and self.source in ("control", "a11y") \
            and _contains(self.rect, self.x, self.y)


@dataclasses.dataclass(frozen=True)
class Letterbox:
    """The image a pointing model sees, plus how to undo the fit:
    `src` pixels -> sent pixels is `p * scale + pad`. Padding is black
    bars; a model point inside them has no source pixel and maps to None."""
    b64: str
    width: int                # sent image size
    height: int
    scale_x: float = 1.0
    scale_y: float = 1.0
    pad_x: float = 0.0
    pad_y: float = 0.0
    src_w: int = 0            # source (pre-fit) size
    src_h: int = 0

    @classmethod
    def stretched(cls, b64: str, width: int, height: int,
                  src_w: int, src_h: int) -> "Letterbox":
        """No padding, plain per-axis scaling (identity when sizes match)."""
        return cls(b64, width, height, width / max(1, src_w),
                   height / max(1, src_h), 0.0, 0.0, src_w, src_h)

    def to_shot(self, px: float, py: float) -> tuple[int, int] | None:
        """Point in the sent image -> source pixels, or None when it sits
        in the padding (refused, never clamped onto the image edge)."""
        nw, nh = self.src_w * self.scale_x, self.src_h * self.scale_y
        if (px < self.pad_x - 1 or py < self.pad_y - 1
                or px > self.pad_x + nw + 1 or py > self.pad_y + nh + 1):
            return None
        x = (px - self.pad_x) / self.scale_x
        y = (py - self.pad_y) / self.scale_y
        return (int(round(max(0.0, min(x, self.src_w)))),
                int(round(max(0.0, min(y, self.src_h)))))

    @property
    def padded(self) -> bool:
        return self.pad_x > 0 or self.pad_y > 0


class Shot:
    """One screen capture: full-resolution PNG b64 + its pixel size."""

    def __init__(self, b64: str, width: int, height: int,
                 origin: tuple | None = None, output: str | None = None):
        self.b64, self.width, self.height = b64, int(width), int(height)
        # the output a raw `grim -o` capture shows (its pixels are that
        # output's own scale); None for the whole-layout canvas
        self.output = output
        # logical (x, y) of the image's top-left when stage_capture
        # normalized it to logical size (pixels are then logical px);
        # None = raw grim canvas (max-scale pixels)
        self.origin = tuple(origin) if origin is not None else None

    @property
    def normalized(self) -> bool:
        return self.origin is not None

    @classmethod
    def from_bytes(cls, raw: bytes, origin: tuple | None = None,
                   output: str | None = None) -> "Shot | None":
        if _PIL_AVAILABLE:
            try:
                w, h = Image.open(io.BytesIO(raw)).size
            except Exception:
                return None
        else:
            import struct
            if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
                return None
            w, h = struct.unpack(">II", raw[16:24])
        if not (w and h):
            return None
        return cls(base64.b64encode(raw).decode(), w, h, origin, output)

    def scaled(self, max_side: int):
        """(b64, w, h) with the long side capped at max_side. Providers
        downscale big images server-side to an unknowable size; sending a
        known size keeps their coordinates mappable."""
        longest = max(self.width, self.height)
        if not _PIL_AVAILABLE or max_side <= 0 or longest <= max_side:
            return self.b64, self.width, self.height
        k = max_side / float(longest)
        w, h = max(1, round(self.width * k)), max(1, round(self.height * k))
        try:
            im = Image.open(io.BytesIO(base64.b64decode(self.b64)))
            buf = io.BytesIO()
            im.convert("RGB").resize((w, h)).save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode(), w, h
        except Exception:
            return self.b64, self.width, self.height

    def letterboxed(self) -> Letterbox:
        """Fit the screenshot into the closest Clicky pointing resolution
        (`1024x768`, `1280x800`, or `1366x768`) WITHOUT stretching: scale
        uniformly to fit, centre it, pad with black. A model sees an
        undistorted monitor; `Letterbox.to_shot` removes the padding."""
        rw, rh = pick_pointing_resolution(self.width, self.height)
        plain = Letterbox.stretched(self.b64, self.width, self.height,
                                    self.width, self.height)
        if (self.width, self.height) == (rw, rh) or not _PIL_AVAILABLE:
            return plain
        k = min(rw / self.width, rh / self.height)
        nw, nh = max(1, round(self.width * k)), max(1, round(self.height * k))
        pad_x, pad_y = (rw - nw) // 2, (rh - nh) // 2
        try:
            im = Image.open(io.BytesIO(base64.b64decode(self.b64)))
            canvas = Image.new("RGB", (rw, rh), (0, 0, 0))
            canvas.paste(im.convert("RGB").resize((nw, nh)), (pad_x, pad_y))
            buf = io.BytesIO()
            canvas.save(buf, format="PNG")
            return Letterbox(base64.b64encode(buf.getvalue()).decode(),
                             rw, rh, nw / self.width, nh / self.height,
                             float(pad_x), float(pad_y),
                             self.width, self.height)
        except Exception:
            return plain


# ---------------------------------------------------------- frame math
#
# Aspect-matched pointing resolution table and coordinate scaling ported
# from farzaa/clicky `leanring-buddy/ElementLocationDetector.swift` (MIT).
# Source: https://github.com/farzaa/clicky

POINTING_RESOLUTIONS: tuple[tuple[int, int], ...] = (
    (1024, 768),   # 4:3   = 1.333 (legacy displays)
    (1280, 800),   # 16:10 = 1.600 (MacBook Air/Pro, 16:10 panels)
    (1366, 768),   # ~16:9 = 1.779 (external monitors, ultrawide fallback)
)


def pick_pointing_resolution(width: int, height: int) -> tuple[int, int]:
    """Pick the pointing resolution from `POINTING_RESOLUTIONS` whose aspect
    ratio is closest to `(width, height)`, defaulting to (1280, 800)."""
    try:
        w = int(width)
        h = int(height)
    except (TypeError, ValueError):
        return (1280, 800)
    if w <= 0 or h <= 0:
        return (1280, 800)
    display_ratio = float(w) / float(max(1, h))
    best_w, best_h = 1280, 800
    smallest_diff = float("inf")
    for rw, rh in POINTING_RESOLUTIONS:
        ratio = float(rw) / float(rh)
        diff = abs(display_ratio - ratio)
        if diff < smallest_diff:
            smallest_diff = diff
            best_w, best_h = rw, rh
    return (best_w, best_h)


def _scale(m: dict) -> float:
    try:
        s = float(m.get("scale", 1) or 1)
    except (TypeError, ValueError):
        s = 1.0
    return s if s > 0 else 1.0


def convert(x: float, y: float, frame: str, mons: list,
            output: str | None = None, origin: tuple | None = None) -> tuple:
    """Point in `frame` -> compositor-global logical (int, int).
    `origin` is a canvas-frame point's logical origin when the shot knows
    it (a normalized single-output shot); else the layout bbox origin."""
    if frame in ("global", "logical"):
        return int(round(x)), int(round(y))
    mons = [m for m in (mons or []) if isinstance(m, dict)]
    from . import points
    if frame == "canvas":
        ox, oy = origin if origin is not None else \
            points.logical_bbox(mons)[:2]
        return int(round(x + ox)), int(round(y + oy))
    if frame != "shot":
        raise ValueError(f"unknown frame {frame!r}")
    if not mons:
        return int(round(x)), int(round(y))
    one = next((m for m in mons if output and m.get("name") == output),
               None)
    if one is not None:
        s = _scale(one)
        return (int(round(one.get("x", 0) + x / s)),
                int(round(one.get("y", 0) + y / s)))
    # grim composites the whole layout at the highest output scale
    lx, ly = points.raw_canvas_to_logical(x, y, mons)
    return points.round_px(lx), points.round_px(ly)


# ------------------------------------------------------------ settings

def _f(v, default: float) -> float:
    try:
        r = float(v)
        return r if math.isfinite(r) else default
    except (TypeError, ValueError):
        return default


def vlm_cfg(cfg: dict | None) -> dict:
    """The config `_vlm_locate` calls `brain.chat` with. Empty
    `[ground] vlm_brain` leaves it untouched (grounding uses the act
    brain). A set `name:model` becomes the only brain in a config COPY:
    it is the default and `[brain] fallback` is emptied, so a down or slow
    grounding model raises ProviderDown instead of silently handing the
    screenshot to another model. The caller's config is never changed."""
    cfg = cfg or {}
    spec = str((cfg.get("ground", {}) or {}).get("vlm_brain") or "").strip()
    if not spec:
        return cfg
    brain = dict(cfg.get("brain", {}) or {})
    brain["default"], brain["fallback"] = spec, ""
    return {**cfg, "brain": brain}


def settings(cfg: dict | None) -> dict:
    gc = (cfg or {}).get("ground", {}) or {}
    health = (cfg or {}).get("health", {}) or {}
    brain = (cfg or {}).get("brain.uitars", {}) or {}
    url = (gc.get("uitars_url") or health.get("uitars")
           or brain.get("base_url") or "http://127.0.0.1:8081")
    url = str(url).rstrip("/")
    if url.endswith("/v1"):
        url = url[:-3]
    local = config.local_enabled(cfg)
    return {
        "providers": [p.strip() for p in str(
            gc.get("providers", "control,a11y,vlm,uitars")).split(",")
            if p.strip() and (local or p.strip() != "uitars")],
        "min_conf": _f(gc.get("min_confidence"), 0.5),
        "budget": _f(gc.get("budget_ms"), 1200.0) / 1000.0,
        "fallback": _f(gc.get("fallback_timeout_ms"), 5000.0) / 1000.0,
        "uitars_url": url,
        "uitars_model": str(gc.get("uitars_model", "ui-tars")),
        "uitars_coords": str(gc.get("uitars_coords", "px")),
        "max_side": int(_f(gc.get("max_side"), 1280.0)),
        "a11y_frame": str(gc.get("a11y_frame", "global")),
    }


# ----------------------------------------------------------- transport

def _post_json(url: str, body: dict, timeout: float,
               headers: dict | None = None):
    """POST JSON, return the decoded body; None when it is not JSON;
    ProviderDown when the endpoint is unreachable."""
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise ProviderDown(str(e)) from None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _is_loopback(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


# -------------------------------------------------------------- UI-TARS

_NUM = r"-?\d+(?:\.\d+)?"
_PAIR = re.compile(rf"\(\s*({_NUM})\s*,\s*({_NUM})\s*\)")
_BARE = re.compile(rf"(?<![\w.])({_NUM})\s*,\s*({_NUM})(?![\w.])")


def parse_uitars_text(text, size: tuple, coords: str = "px"):
    """UI-TARS reply -> (x, y) in the sent image's pixels, or None.
    Accepts `(x,y)`, `click(start_box='(x,y)')`, `<|box_start|>(x,y)
    <|box_end|>`, bare `x, y`. Floats <= 1 are relative; coords=rel1000
    means 0..1000. Anything out of bounds or non-finite is malformed."""
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        return None
    m = _PAIR.search(text) or _BARE.search(text)
    if not m:
        return None
    try:
        a, b = float(m.group(1)), float(m.group(2))
    except ValueError:
        return None
    if not (math.isfinite(a) and math.isfinite(b)):
        return None
    w, h = size
    if "." in m.group(1) + m.group(2):
        if not (0.0 <= a <= 1.0 and 0.0 <= b <= 1.0):
            return None
        a, b = a * w, b * h
    elif coords == "rel1000":
        a, b = a * w / 1000.0, b * h / 1000.0
    if a < 0 or b < 0 or a > w or b > h:
        return None
    return int(round(a)), int(round(b))


def _logprob_conf(choice: dict) -> float | None:
    try:
        toks = choice["logprobs"]["content"]
        lps = [float(t["logprob"]) for t in toks
               if isinstance(t, dict)
               and re.search(r"\d", str(t.get("token", "")))]
        lps = [v for v in lps if math.isfinite(v)]
        if lps:
            return max(0.0, min(1.0, math.exp(sum(lps) / len(lps))))
    except (KeyError, TypeError, ValueError):
        pass
    return None


_UITARS_PROMPT = ("Output only the coordinate of one point in your "
                  "response. What element matches the following task: ")


def _uitars(ctx) -> Candidate | None:
    st = ctx.st
    if not _is_loopback(st["uitars_url"]):
        raise Skip("uitars url is not loopback; screenshots stay local")
    b64, w, h = ctx.shot.scaled(st["max_side"])
    data = _post_json(
        st["uitars_url"] + "/v1/chat/completions",
        {"model": st["uitars_model"], "temperature": 0, "max_tokens": 48,
         "logprobs": True,
         "messages": [{"role": "user", "content": [
             {"type": "text", "text": _UITARS_PROMPT + ctx.target},
             {"type": "image_url",
              "image_url": {"url": "data:image/png;base64," + b64}}]}]},
        ctx.timeout)
    try:
        choice = data["choices"][0]
        text = choice["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    xy = parse_uitars_text(text, (w, h), st["uitars_coords"])
    if xy is None:
        return None
    conf = _logprob_conf(choice)
    return Candidate(xy[0], xy[1], 0.8 if conf is None else conf,
                     "uitars", size=(w, h), label=ctx.target)


# ----------------------------------------------------------------- a11y

_NAME_KEYS = ("label", "title", "name", "description", "text", "value")
_FOCUS_KEYS = ("focused", "is_focused", "active", "is_active")


def _rect(v):
    """frame -> (x, y, w, h) floats or None."""
    try:
        if isinstance(v, dict):
            x, y = v["x"], v["y"]
            w = v["width"] if "width" in v else v["w"]
            h = v["height"] if "height" in v else v["h"]
        elif isinstance(v, (list, tuple)) and len(v) == 4:
            x, y, w, h = v
        else:
            return None
        r = tuple(float(n) for n in (x, y, w, h))
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(n) for n in r) or r[2] <= 0 or r[3] <= 0:
        return None
    return r


def _contains(rect, x, y):
    r = _rect(rect)
    return r is not None and r[0] <= x < r[0] + r[2] \
        and r[1] <= y < r[1] + r[3]


def _focused_window(listing):
    wins = listing.get("windows") if isinstance(listing, dict) else None
    for w in wins if isinstance(wins, list) else []:
        if not isinstance(w, dict) or not any(w.get(k)
                                              for k in _FOCUS_KEYS):
            continue
        pid = w.get("pid")
        wid = w.get("window_id", w.get("id"))
        if isinstance(pid, int) and isinstance(wid, int):
            return w, pid, wid
    return None


def _a11y(ctx) -> Candidate | None:
    """Accessibility-tree path via cua `get_window_state`. The element
    schema is unverified against a live driver (docs/LINUX.md spike), so
    parsing is tolerant and anything unexpected yields None, which sends
    the chain on to the pixel providers."""
    from . import vpointer as _vp
    if _vp.is_isolated(ctx.cfg):
        # the cua daemon is bound to the owner's live compositor
        raise Skip("isolated session: cua is not instance-scoped")
    cua = ctx.cua
    if cua is None or not cua.available():
        raise Skip("cua-driver not available")
    from . import cua as _cua
    try:
        fw = _focused_window(cua.list_windows(
            timeout=min(ctx.timeout, 0.5)))
        if fw is None:
            raise Skip("no focused window")
        win, pid, wid = fw
        tree = cua.window_state(pid, wid, timeout=max(ctx.timeout, 0.1))
    except _cua.CuaError as e:
        if e.cua_code in (_cua.DOWN, _cua.TIMEOUT):
            raise ProviderDown(str(e)) from None
        return None
    els = tree.get("elements") if isinstance(tree, dict) else None
    if not isinstance(els, list):
        return None
    want = ctx.target.strip().casefold()
    point = getattr(ctx, "point", None)
    best, score = [], 0.0
    for el in els:
        if not isinstance(el, dict):
            continue
        rect = _rect(el.get("frame", el.get("bounds")))
        names = [el[k].strip().casefold() for k in _NAME_KEYS
                 if isinstance(el.get(k), str) and el[k].strip()]
        if rect is None or (not names and point is None):
            continue
        if point is not None:
            role = str(el.get("role", "")).casefold().removeprefix("ax")
            if role in (
                    "window", "application", "document", "webarea",
                    "root", "desktop"):
                continue
            x, y, w, h = rect
            if ctx.st["a11y_frame"] == "window":
                wr = _rect(win.get("frame", win.get("bounds")))
                if wr is None:
                    continue
                x, y = x + wr[0], y + wr[1]
            rect = (x, y, w, h)
            label = names[0] if names else str(
                el.get("id") or el.get("role") or "")
            if label and _contains(rect, *point):
                best.append((rect, label))
            continue
        sc = 1.0 if want in names else (
            0.85 if any(want in n or n in want for n in names) else 0.0)
        if sc > score:
            best, score = [rect], sc
        elif sc == score and sc > 0:
            best.append(rect)
    if not best:
        return None
    if point is not None:
        rect, label = min(best, key=lambda item: item[0][2] * item[0][3])
        return Candidate(*point, 1.0, "a11y", frame="global",
                         label=label, window=str(win.get("title") or ""),
                         rect=rect)
    x, y, w, h = best[0]
    if ctx.st["a11y_frame"] == "window":
        wr = _rect(win.get("frame", win.get("bounds")))
        if wr is None:
            return None
        x, y = x + wr[0], y + wr[1]
    conf = score if len(set(best)) == 1 else 0.4   # ambiguous -> low
    return Candidate(x + w / 2.0, y + h / 2.0, conf, "a11y", frame="global",
                     label=ctx.target,
                     window=str(win.get("title") or win.get("name") or ""),
                     rect=(x, y, w, h))


# ------------------------------------------------- control channel (U3)

def _control(ctx) -> Candidate | None:
    """Per-app control channel (KTD3): the app's own widget registry —
    `ui.elements` id/label/rect — ahead of the vision providers when
    the focused app ships a channel (FilmCraft: `--control 9876`,
    registered in wisp/control.py).

    Channel rects are window-local points translated against the app's
    live compositor window bounds; a rect whose center can't be placed
    inside those bounds is dropped — the channel is unauthenticated
    loopback and a squatting process must not redirect a click outside
    the app's window. Dispatch stays on the standard cua pixel path.
    """
    from . import control as _ctl
    from . import trace as _trace
    win = _ctl.focused_window(cua=ctx.cua)
    if win is None:
        raise Skip("no focused window")
    ep = _ctl.AppControlRegistry(ctx.cfg).match(win)
    if ep is None:
        raise Skip("focused app has no control channel")
    st = _ctl.settings(ctx.cfg)
    try:
        with _ctl.ControlClient(
                ep.host, ep.port,
                connect_s=min(ctx.timeout, st["connect_s"]),
                read_s=max(0.3, min(ctx.timeout + 0.5,
                                    st["read_s"]))) as cli:
            els = cli.elements()
            try:
                insp = cli.inspect()
            except _ctl.ControlError:
                insp = {}      # elements alone still ground + snapshot
    except _ctl.ControlError as e:
        # absent channel degrades to the generic lane; a STALLED or
        # garbage one reports down so tried==down reads ground_down
        if e.code == "down":
            raise Skip(f"control channel unreachable: {e}") from None
        raise ProviderDown(f"control channel {e.code}") from None
    # match the target against element id/label, a11y-style scoring
    want = ctx.target.strip().casefold()
    point = getattr(ctx, "point", None)
    if point is not None and not _contains(win.get("bounds"), *point):
        # resolve_rect confines its CENTER for named grounding. A numeric
        # point must itself stay inside the focused app: an oversized
        # unauthenticated control rect cannot license another window.
        return None
    score = 0.0
    cands = []
    ppt = (insp.get("pixelsPerPoint") if isinstance(insp, dict)
           else None)
    for el in els:
        if point is not None:
            rect = _ctl.resolve_rect(el.get("rect"), win, ppt=ppt,
                                     slack=st["slack_px"])
            if _contains(rect, *point):
                cands.append(el)
            continue
        keys = [n.casefold() for n in (el.get("id"), el.get("label"))
                if n]
        if not keys:
            continue
        sc = 1.0 if want in keys else (
            0.85 if any(want in n or n in want for n in keys) else 0.0)
        if sc > score:
            cands, score = [el], sc
        elif sc == score and sc > 0:
            cands.append(el)
    # validate each top-scored rect against compositor bounds; the
    # first that lands inside the app's window grounds the click
    el = grect = None
    if point is not None:
        cands.sort(key=lambda item: item["rect"][2] * item["rect"][3])
    for cand_el in cands:
        grect = _ctl.resolve_rect(cand_el.get("rect"), win, ppt=ppt,
                                  slack=st["slack_px"])
        if grect is not None:
            el = cand_el
            break
    hit = {"id": el["id"], "label": el.get("label", ""),
           "rect": list(el["rect"])} if el is not None else None
    # the pre-dispatch snapshot for verify's control rung — recorded
    # whether or not the target matched (a miss still leaves usable
    # before-state for the diff)
    _ctl.note_before(_trace.current(), ep.app, insp, els, hit=hit,
                     cap=st["element_cap"])
    if el is None:
        return None
    cx, cy = point if point is not None else (
        grect[0] + grect[2] / 2.0, grect[1] + grect[3] / 2.0)
    conf = 1.0 if point is not None else (
        score if len(cands) == 1 else 0.4)    # ambiguous name -> low
    return Candidate(cx, cy, conf, "control", frame="global",
                     label=el.get("label") or el["id"],
                     window=win.get("title") or "", rect=grect)


# ------------------------------------------------- Jev (vision fallback)

def _prob(v) -> float:
    try:
        p = float(v)
    except (TypeError, ValueError):
        return 0.0
    return p if math.isfinite(p) and 0.0 <= p <= 1.0 else 0.0


def _jev_locate(screenshot_b64: str, target: str, region_hint: str,
                power: float, model: str | None, cfg: dict | None,
                timeout: float):
    """#77's engine: noul patch probabilities -> power-sharpened center
    of mass. Returns (x, y, max_probability) in screenshot px, or None.
    ProviderDown when the endpoint is unreachable."""
    deadline = time.monotonic() + max(0.0, _f(timeout, 0.0))
    if not _PIL_AVAILABLE:
        raise Skip("PIL not installed")
    try:
        raw_bytes = base64.b64decode(screenshot_b64)
        image = Image.open(io.BytesIO(raw_bytes))
    except Exception:
        return None

    width, height = image.size
    hint = (region_hint or "").lower()

    # 1. Determine Region of Interest (ROI)
    if any(k in hint for k in ("menu", "bar", "top", "panel", "status")):
        y_min, y_max = 0, min(54, height)
    elif any(k in hint for k in ("dock", "bottom", "taskbar")):
        y_min, y_max = max(0, height - 70), height
    else:
        y_min, y_max = 0, height

    # 2. Extract candidate icon/element patches (36x36 with stride 18)
    patch_size = 36
    stride = 18
    candidates = []

    for y in range(y_min, max(y_min + 1, y_max - patch_size + 1), stride):
        for x in range(0, max(1, width - patch_size + 1), stride):
            box = (x, y, x + patch_size, y + patch_size)
            patch = image.crop(box)
            buf = io.BytesIO()
            patch.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode()
            candidates.append({
                "x": x + patch_size // 2,
                "y": y + patch_size // 2,
                "b64": b64
            })

    if not candidates:
        return None

    # Cap to top candidate patches to stay within token / batch budgets
    max_patches = 40
    if len(candidates) > max_patches:
        # Uniform sampling across candidate range
        step = len(candidates) / max_patches
        candidates = [candidates[int(i * step)] for i in range(max_patches)]

    # 3. Formulate `noul` (Bernoulli) questions
    questions = {}
    for i, c in enumerate(candidates):
        questions[f"p_{i}"] = {
            "type": "noul",
            "instructions": f"Does this image crop clearly show the {target}?"
        }

    chosen_model = model or (cfg or {}).get("agent", {}).get(
        "model", "typesafe/jev-1.13")

    payload = {
        "model": chosen_model,
        "state": f"Ground UI element on desktop: {target}",
        "questions": questions
    }
    try:
        key = config.load_api_key()
    except Exception:
        key = ""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    data = _post_json(
        config.JEV_ENDPOINT, payload, remaining,
        {"Authorization": f"Bearer {key}",
         "HTTP-Referer": "https://github.com/duketopceo/wisp",
         "X-Title": "Wisp Grounding Agent"})
    answers = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(answers, dict):
        return None

    # 4. Extract calibrated probabilities
    probs = []
    coords = []
    for i, c in enumerate(candidates):
        a = answers.get(f"p_{i}")
        probs.append(_prob(a.get("noul", 0.0)) if isinstance(a, dict)
                     else 0.0)
        coords.append([c["x"], c["y"]])

    if not probs:
        return None

    max_p = max(probs)
    if max_p < 0.20:
        return None

    # 5. Power-Level Sharpening (P^α)
    # Raising probabilities to power α cools temperature, suppressing noise to zero
    powered = [p ** power for p in probs]
    sum_powered = sum(powered)

    if sum_powered <= 1e-9:
        best_idx = probs.index(max_p)
        return int(coords[best_idx][0]), int(coords[best_idx][1]), max_p

    # 6. Probabilistic Centering (Center of Mass Expectation E[X, Y])
    weights = [w / sum_powered for w in powered]
    center_x = sum(coords[i][0] * weights[i] for i in range(len(coords)))
    center_y = sum(coords[i][1] * weights[i] for i in range(len(coords)))

    return int(round(center_x)), int(round(center_y)), max_p


_VLM_POINT_PROMPT = (
    "Locate the UI element described as: {target}{hint}.\n"
    "The attached screenshot is {rw}x{rh} pixels (origin 0,0 at top-left).\n"
    "Reply with ONLY one tag of the form `[POINT:<x>,<y>:{target}]`, "
    "replacing <x> and <y> with the integer pixel coordinates of the "
    "exact center of the element (for example `[POINT:412,230:{target}]`), "
    "or `NONE` if it is not visible or the target is ambiguous. Do not "
    "add prose."
)


# One whole-reply point tag: integer pixels or decimal fractions, optional
# label, surrounding/inner whitespace tolerated.
_POINT_TAG = re.compile(
    r"\[POINT:\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*"
    r"(?::([^\[\]]*))?\]")
_LABEL_FILLER = frozenset((
    "the", "a", "an", "button", "labelled", "labeled", "called", "named",
    "with", "text", "icon", "link", "field", "tab", "element"))


def _label_tokens(text: str) -> list:
    words = re.findall(r"[^\W_]+", str(text).casefold())
    return [w for w in words if w not in _LABEL_FILLER]


def _label_names_target(label: str, target: str) -> bool:
    """The model's label names the requested target: equal after
    normalising (case, spacing, quotes, "the button labelled" phrasing),
    or one is a whole-word run inside the other. "2" never matches "12"."""
    a, b = _label_tokens(label), _label_tokens(target)
    if not a or not b:
        return False
    ja, jb = f" {' '.join(a)} ", f" {' '.join(b)} "
    return ja in jb or jb in ja


_VLM_FRACTION_PROMPT = (
    "Locate the UI element described as: {target}{hint}.\n"
    "The attached screenshot is {rw}x{rh} pixels (origin 0,0 at top-left).\n"
    "Reply with ONLY one tag of the form `[POINT:<x>,<y>:{target}]`, "
    "replacing <x> and <y> with the position of the exact center of the "
    "element as decimal fractions of the image width and height (each "
    "between 0.0 and 1.0, origin top-left), or `NONE` if it is not "
    "visible or the target is ambiguous. Do not add prose."
)


# Pointing coordinates each hosted model family documents (see
# scripts/grounding_bakeoff.py: scoring a 0-1000 answer as pixels read as a
# total miss). A match overrides the host-based fraction/pixel guess below.
_NORM1000_MODELS = ("gemini", "gemma", "qwen3-vl", "qwen3vl")
_NORM1000_PROMPT = (
    "Locate the UI element described as: {target}{hint}.\n"
    "The attached screenshot is {rw}x{rh} pixels. Reply with ONLY one tag "
    "of the form `[POINT:<x>,<y>:{target}]` where <x> and <y> are the exact "
    "center of the element as integers from 0 to 1000 (0,0 is the top-left "
    "corner, 1000,1000 the bottom-right, whatever the image size), or "
    "`NONE` if it is not visible or the target is ambiguous. No prose."
)


def _model_of(vcfg: dict) -> str:
    spec = str(((vcfg or {}).get("brain", {}) or {}).get("default") or "")
    return spec.split(":", 1)[1].lower() if ":" in spec else spec.lower()


def model_wants_norm1000(model: str) -> bool:
    """True for a model family that points in 0-1000 coordinates."""
    m = str(model or "").lower()
    return any(k in m for k in _NORM1000_MODELS)


def _wants_norm1000(vcfg: dict) -> bool:
    return model_wants_norm1000(_model_of(vcfg))


def norm1000_to_px(x: float, y: float, width: int, height: int):
    """A 0-1000 point (the same convention `to_pixel_reply` rewrites) as
    pixels of a `width` x `height` screen, clamped to its last pixel, or
    None when it is outside 0..1000 or not finite."""
    try:
        a, b = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(a) and math.isfinite(b)
            and 0 <= a <= 1000 and 0 <= b <= 1000) \
            or width <= 0 or height <= 0:
        return None
    return (min(width - 1, int(round(a * width / 1000.0))),
            min(height - 1, int(round(b * height / 1000.0))))


def to_pixel_reply(text: str, box: Letterbox, convention: str) -> str:
    """Rewrite a lone `[POINT:a,b:label]` answer given as `norm1000` into
    pixels of the sent image. Anything else (prose, NONE, a number outside
    0..1000) is returned unchanged and then fails to parse as a point."""
    if convention != "norm1000" or not text:
        return text
    m = _POINT_TAG.fullmatch(text.strip())
    if not m:
        return text
    a, b = float(m.group(1)), float(m.group(2))
    if not (0 <= a <= 1000 and 0 <= b <= 1000):
        return text
    return (f"[POINT:{a / 1000 * box.width:.1f},"
            f"{b / 1000 * box.height:.1f}:{m.group(3) or ''}]")


def _wants_fractions(vcfg: dict) -> bool:
    """Hosted models point far better in fractions of the image (replay:
    llama-4-maverick 9/9 within 60 px, but guesses when told pixels);
    local pixel-trained VLMs (qwen2.5vl, lfm3-vl, ui-tars) want pixels."""
    from urllib.parse import urlparse
    from . import brain
    try:
        url = str(brain.provider(vcfg).get("base_url") or "")
    except Exception:
        return False
    host = (urlparse(url).hostname or "").lower()
    return bool(host) and host not in ("localhost", "127.0.0.1", "::1")


def _vlm_locate(shot: Shot, target: str, region_hint: str = "",
                cfg: dict | None = None,
                timeout: float = 5.0) -> Tuple[int, int, float] | None:
    """Single-shot aspect-matched VLM pointing (HeyClicky parity).
    Letterboxes `shot` into `pick_pointing_resolution` (no stretching),
    asks `brain.chat` for a single target-labelled `[POINT:x,y:label]`, and
    maps back to `shot` pixels via `Letterbox.to_shot` (a point in the
    padding is refused). Legacy bare coordinates are
    retained only as unsupported, zero-confidence predictions."""
    from . import brain
    deadline = time.monotonic() + max(0.0, _f(timeout, 5.0))
    box = shot.letterboxed()
    b64, rw, rh = box.b64, box.width, box.height
    hint_str = f" (region hint: {region_hint})" if region_hint else ""
    vcfg = vlm_cfg(cfg)
    norm = _wants_norm1000(vcfg)
    prompt = (_NORM1000_PROMPT if norm else _VLM_FRACTION_PROMPT
              if _wants_fractions(vcfg) else _VLM_POINT_PROMPT).format(
        target=target, hint=hint_str, rw=rw, rh=rh)
    if box.padded:
        prompt += (" Black bars at the edges are padding, not part of "
                   "the screen.")
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ],
    }]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    try:
        res = brain.chat(messages, vcfg, timeout=remaining)
        text = str((res or {}).get("content") or "").strip()
    except Exception as e:
        raise ProviderDown(str(e)) from None
    if not text or text.upper() == "NONE":
        return None
    if norm:
        text = to_pixel_reply(text, box, "norm1000")
    return parse_vlm_reply(text, box, target)


def parse_vlm_reply(text: str, box: Letterbox,
                    target: str) -> Tuple[int, int, float] | None:
    """A pointing model's reply -> (x, y, confidence) in source pixels, or
    None (no point, out of the sent image, or inside the padding)."""
    from . import points as _points
    rw, rh = box.width, box.height
    # Bounds alone are not target support. Bare coordinates, conflicting
    # marks/labels and hedged prose remain untrusted predictions; only a
    # single explicit mark naming the requested target gets the supported
    # response score. This is not calibrated correctness or element proof:
    # the executor still independently requires observed element evidence.
    px_py, supported = None, False
    m = _POINT_TAG.fullmatch(text)
    if m:
        xs, ys = m.group(1), m.group(2)
        px_py = (float(xs), float(ys))
        if ("." in xs or "." in ys) and 0 <= px_py[0] <= 1 \
                and 0 <= px_py[1] <= 1:
            # a decimal pair in 0..1 is a fraction of the image (llama-4
            # answers this way unprompted); integers are always pixels
            px_py = (px_py[0] * rw, px_py[1] * rh)
        supported = _label_names_target(m.group(3) or "", target)
    else:
        _, marks = _points.extract(text)
        if marks:
            px_py = (float(marks[0]["x"]), float(marks[0]["y"]))
        else:
            xy = parse_uitars_text(text, (rw, rh), "px")
            if xy is not None:
                px_py = (float(xy[0]), float(xy[1]))
    if px_py is None:
        return None
    if px_py[0] < 0 or px_py[1] < 0 or px_py[0] > rw or px_py[1] > rh:
        return None
    mapped = box.to_shot(*px_py)
    if mapped is None:
        return None            # a point in the padding is no target
    return mapped[0], mapped[1], 0.85 if supported else 0.0


def _vlm(ctx) -> Candidate | None:
    hint = ctx.region_hint or (
        "menu bar" if any(w in ctx.target.lower()
                          for w in ("menu", "bar", "top", "panel")) else "")
    r = _vlm_locate(ctx.shot, ctx.target, hint, ctx.cfg, ctx.timeout)
    if r is None:
        return None
    return Candidate(r[0], r[1], r[2], "vlm",
                     size=(ctx.shot.width, ctx.shot.height),
                     label=ctx.target)


def _jev(ctx) -> Candidate | None:
    deadline = time.monotonic() + max(0.0, _f(ctx.timeout, 0.0))
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    hint = ctx.region_hint or (
        "menu bar" if any(w in ctx.target.lower()
                          for w in ("menu", "bar", "top", "panel")) else "")
    gc = (ctx.cfg or {}).get("ground", {}) or {}
    best_low = None
    # Older explicit "jev"-only chains retain their VLM-first fallback.
    # An explicit vlm provider owns that attempt in a modern chain; never
    # make the same vision request again from the patch provider.
    if "vlm" not in ctx.st["providers"] and gc.get("jev_patches") != "true":
        try:
            vr = _vlm_locate(ctx.shot, ctx.target, hint, ctx.cfg, remaining)
        except ProviderDown:
            vr = None
        if time.monotonic() >= deadline:
            return None
        if vr is not None:
            best_low = Candidate(vr[0], vr[1], vr[2], "vlm",
                                 size=(ctx.shot.width, ctx.shot.height),
                                 label=ctx.target)
            if best_low.confidence >= ctx.st["min_conf"]:
                return best_low
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    r = _jev_locate(ctx.shot.b64, ctx.target, hint, 6.0, None, ctx.cfg,
                    remaining)
    if r is None:
        return best_low
    if best_low is not None and best_low.confidence > r[2]:
        return best_low
    return Candidate(r[0], r[1], r[2], "jev",
                     size=(ctx.shot.width, ctx.shot.height),
                     label=ctx.target)


# ---------------------------------------------------------------- chain

PROVIDERS = {
    "control": {"fn": _control, "fast": True},
    "a11y": {"fn": _a11y, "fast": True},
    "uitars": {"fn": _uitars, "fast": True},
    "vlm": {"fn": _vlm, "fast": False},
    "jev": {"fn": _jev, "fast": False},
}


class _Ctx:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def target_at_point(x: int, y: int, cfg: dict | None = None) -> Target | None:
    """Read-only element hit test in global logical coordinates.

    This is evidence, not another model prediction. A named VLM/label or
    numeric model point can use the same live control/a11y element.
    """
    from . import cancel
    cfg = cfg or {}
    st = settings(cfg)
    try:
        cua = _default_cua()
    except Exception:
        cua = None
    ctx = _Ctx(target="", point=(x, y), cfg=cfg, st=st,
               timeout=st["budget"], cua=cua)
    for provider in (_control, _a11y):
        cancel.check()
        try:
            c = provider(ctx)
        except cancel.Cancelled:
            raise
        except Exception:
            continue
        if c is not None and _contains(c.rect, x, y) \
                and c.confidence >= st["min_conf"]:
            return Target(x, y, "global", c.confidence, c.source,
                          c.label, c.window, c.rect)
    return None


# roles where the point inside the element is the point: a caret position,
# a slider value, a scroll-bar page, a canvas spot. Never recentred.
_POSITIONAL_ROLES = frozenset({
    "text", "entry", "password text", "terminal", "slider", "scroll bar",
    "spin button", "progress bar", "canvas", "drawing area", "image",
    "document text", "paragraph", "editbar", "table", "tree table",
    "list", "tree", "document web", "document frame", "map"})


def snap_target(target: "Target", cfg: dict | None = None, tree=None):
    """Move a pixel click to the centre of the AT-SPI element under it.

    Only within the element the point already lies in: if the centre
    belongs to a different (smaller, overlapping) element, the point stays.
    Snap is NOT click-contract evidence (docs/ACCURACY.md): the result
    keeps its source and carries no bounds, so `element_backed` stays
    False, and `snapped_from` lets the click guard ask for independent
    evidence at the point the model actually chose.
    """
    if target.frame not in ("global", "logical") or target.snapped \
            or target.element_backed \
            or target.source in ("control", "a11y"):
        return target
    try:
        from . import elementtree as _et
        tree = tree if tree is not None else _et.default_tree()
        el = tree.at_point(target.x, target.y)
        if el is None or str(getattr(el, "role", "") or "") \
                in _POSITIONAL_ROLES:
            return target            # where inside it you click matters
        cx, cy = el.center
        if not _et.contains(el.rect, cx, cy):
            return target
        if tree.at_point(cx, cy) is not el:
            return target
    except Exception:
        return target
    if (cx, cy) == (target.x, target.y):
        return target
    return dataclasses.replace(target, x=cx, y=cy, snapped=True,
                               snapped_from=(target.x, target.y))


_PIXEL_SOURCES = ("vlm", "uitars", "jev")
_BLIND_CONTAINERS = frozenset({
    "window", "application", "document", "webarea", "root", "desktop",
    "group", "panel", "pane", "generic", "unknown", "frame", "section"})


def a11y_blind(cfg: dict | None = None) -> bool:
    """True when the focused window exposes no interactive accessibility
    elements at all (Electron/Chromium/Firefox without a11y, canvases,
    games). Absence of a tree is not evidence that no control is under a
    pixel-grounded point, so the click guard may trust a confident
    pixel-grounded NAMED target there. Fail closed: no cua, no focused
    window, or any error is "not blind"."""
    try:
        cua = _default_cua()
        if cua is None or not cua.available():
            return False
        fw = _focused_window(cua.list_windows(timeout=0.5))
        if fw is None:
            return False
        _win, pid, wid = fw
        tree = cua.window_state(pid, wid, timeout=1.0)
    except Exception:
        return False
    els = tree.get("elements") if isinstance(tree, dict) else None
    if not isinstance(els, list) or not els:
        return False     # an empty reply is a failed read, not blindness
    for el in els:
        if not isinstance(el, dict) or _rect(
                el.get("frame", el.get("bounds"))) is None:
            continue
        role = str(el.get("role", "")).casefold().removeprefix("ax")
        if role not in _BLIND_CONTAINERS:
            return False
    return True


def pixel_grounded_ok(target: "Target", cfg: dict | None = None) -> bool:
    """A named, confident VLM/UI-TARS/Jev point on a window whose a11y
    tree is blind. Numeric model clicks (source "model") never qualify."""
    if target.source not in _PIXEL_SOURCES or target.confidence < 0.8:
        return False
    return a11y_blind(cfg)


def _default_capture(output: str | None = None):
    """Capture the screen (one output via `grim -o` when named) as a Shot
    that knows its logical origin (normalized) or its output (raw)."""
    from . import points, stage_capture
    # a one-output capture would leave its origin in the global that maps
    # the turn's screenshot; the origin travels on the Shot instead
    saved = points.SHOT_ORIGIN
    try:
        out, origin = stage_capture.capture_screen_meta(output=output)
    finally:
        if output:
            points.SHOT_ORIGIN = saved
    if not out or not out.exists():
        return None
    try:
        return Shot.from_bytes(out.read_bytes(), origin, output)
    finally:
        out.unlink(missing_ok=True)


def _output_at(mons: list, pt) -> str | None:
    """Name of the monitor whose logical rect holds the point."""
    if pt is None:
        return None
    from . import points
    for m in mons:
        s = points._scale_of(m)
        x0, y0 = m.get("x", 0), m.get("y", 0)
        if (m.get("name") and x0 <= pt[0] < x0 + m.get("width", 0) / s
                and y0 <= pt[1] < y0 + m.get("height", 0) / s):
            return m["name"]
    return None


def _focus_point():
    """Centre of the focused window, logical px, or None."""
    from . import platform
    try:
        geo = platform.active_geometry()
    except Exception:
        return None
    return (geo[0] + geo[2] / 2.0, geo[1] + geo[3] / 2.0) if geo else None


def _cursor_point():
    """Real cursor position, logical px, or None."""
    from . import hypr
    try:
        p = hypr.query("cursorpos")
        return float(p["x"]), float(p["y"])
    except Exception:
        return None


def output_order(mons: list, focus=None, cursor=None) -> list:
    """Outputs to ground on, best first: the focused window's output, the
    cursor's, then the rest. [None] (one whole-layout capture) when the
    layout is unknown or a single output (nothing to choose between)."""
    named = [m["name"] for m in mons if isinstance(m, dict) and m.get("name")]
    if len(named) < 2:
        return [None]
    order = []
    for pt in ((focus or _focus_point)(), (cursor or _cursor_point)()):
        name = _output_at([m for m in mons if isinstance(m, dict)], pt)
        if name and name not in order:
            order.append(name)
    return order + [n for n in named if n not in order]


def _default_cua():
    from . import cua
    return cua.Cua()


def _in_bounds(c: Candidate, shot: Shot) -> bool:
    if not (math.isfinite(c.x) and math.isfinite(c.y)):
        return False
    if c.frame != "shot":
        return True
    w, h = c.size or (shot.width, shot.height)
    return 0 <= c.x <= w and 0 <= c.y <= h


_ELEMENT_LANES = ("control", "a11y")   # global lanes: no pixels, no output


def _attempt(shot: Shot, target: str, cfg: dict, st: dict, providers: dict,
             cua, clock, region_hint: str, pixels_only: bool = False):
    """One pass over the chain. Returns (best, tried, down): `best` is
    the first candidate at/above min confidence, else the strongest
    below it (or None)."""
    deadline = clock() + st["budget"]
    best_low = None
    tried = down = 0
    for name in st["providers"]:
        spec = providers.get(name)
        if not spec or (pixels_only and name in _ELEMENT_LANES):
            continue
        if spec.get("fast", True):
            remaining = deadline - clock()
            if remaining <= 0.02:
                continue                     # P7 budget spent: skip
            timeout = min(remaining, st["budget"])
        else:
            timeout = st["fallback"]         # slow fallback, own budget
        ctx = _Ctx(target=target, region_hint=region_hint, shot=shot,
                   cfg=cfg, st=st, timeout=timeout, cua=cua)
        try:
            c = spec["fn"](ctx)
            tried += 1
        except Skip:
            continue
        except ProviderDown:
            tried += 1
            down += 1
            continue
        except Exception:
            tried += 1
            continue
        if c is None or not _in_bounds(c, shot):
            continue
        conf = c.confidence if math.isfinite(c.confidence) else 0.0
        c.confidence = max(0.0, min(1.0, conf))
        if c.confidence >= st["min_conf"]:
            return c, tried, down
        if best_low is None or c.confidence > best_low.confidence:
            best_low = c
    return best_low, tried, down


def ground_target(target: str, cfg: dict | None = None, *, capture=None,
                  monitors=None, providers=None, cua=None,
                  clock=time.monotonic, region_hint: str = "",
                  output: str | None = None, focus=None,
                  cursor=None) -> Target:
    """Name -> compositor-global Target, or GroundRefused.

    With the default capture on a multi-output layout the model sees ONE
    output at a time: the focused window's, then the cursor's, then each
    remaining output before the target is refused (a target on the other
    monitor stays reachable). `[screen] output` / `output=` pins a single
    output. A caller-supplied `capture()` takes no output and is used
    as-is. One re-observe (fresh captures, full pass) on a missing or
    low-confidence result; never a second. Cancellation
    (`cancel.Cancelled`) propagates."""
    from . import cancel, points
    cfg = cfg or {}
    name = (target or "").strip()
    if not name:
        raise GroundRefused("ground_failed", "empty", "no target given")
    st = settings(cfg)
    use_default = providers is None
    providers = PROVIDERS if use_default else providers
    per_output = capture is None
    capture = capture or _default_capture
    if cua is None and use_default and "a11y" in st["providers"]:
        try:
            cua = _default_cua()
        except Exception:
            cua = None
    if output is None:
        output = (cfg.get("screen", {}) or {}).get("output") or None
    layout = []

    def mons():
        """The monitor layout, read once and only when a mapping or the
        output order needs it."""
        if not layout:
            layout.append(monitors if monitors is not None
                          else points.monitors())
        return layout[0]

    if per_output and not output:
        outputs = output_order(mons(), focus, cursor)
    else:
        outputs = [output]
    best = None
    tried = down = 0
    for _attempt_no in (1, 2):
        cancel.check()
        shots = 0
        for i, out_name in enumerate(outputs):
            cancel.check()
            shot = capture(output=out_name) if per_output else capture()
            if shot is None:
                continue
            shots += 1
            got, t, d = _attempt(shot, name, cfg, st, providers, cua, clock,
                                 region_hint, pixels_only=i > 0)
            tried, down = tried + t, down + d
            if got is not None and (best is None
                                    or got.confidence > best.confidence):
                best = got
            if got is not None and got.confidence >= st["min_conf"]:
                return _grounded(got, shot, mons(), out_name or output, name,
                                 tried, down)
        if not shots:
            raise GroundRefused("ground_failed", "no_capture",
                                "could not capture the screen")
    from . import trace as _trace
    _trace.emit(_trace.current(), "ground_refused", "act",
                {"target": name, "tried": tried, "down": down,
                 "best": (f"{best.source} {best.confidence:.2f}"
                          if best is not None else None)})
    if best is not None:
        raise GroundRefused("ground_failed", "low_confidence",
                            f"{best.source} {best.confidence:.2f} < "
                            f"{st['min_conf']:.2f}")
    if tried and tried == down:
        raise GroundRefused("ground_down", "all_down",
                            "no grounding provider reachable")
    raise GroundRefused("ground_failed", "not_found", name)


def _grounded(best: Candidate, shot: Shot, mons: list, output,
              name: str, tried: int, down: int) -> Target:
    """A confident candidate in `shot` -> compositor-global Target."""
    x, y = best.x, best.y
    frame, origin = best.frame, None
    if frame == "shot":
        w, h = best.size or (shot.width, shot.height)
        x, y = x * shot.width / w, y * shot.height / h
        if shot.normalized:
            # stage_capture already resized to logical size: pixels are
            # logical, offset by the shot's origin
            frame, origin = "canvas", shot.origin
        elif shot.output:
            output = shot.output     # raw `grim -o`: that output's scale
    gx, gy = convert(x, y, frame, mons, output, origin)
    from . import trace as _trace
    _trace.emit(_trace.current(), "ground", "act",
                {"target": name, "src": best.source,
                 "conf": round(best.confidence, 3),
                 "x": gx, "y": gy, "tried": tried, "down": down,
                 "output": shot.output})
    # an element rect the a11y lane resolved rides along so the
    # verify ladder can crop its masked diff to the real bounds
    # instead of a point box (shot-frame rects stay None)
    rect = best.rect if best.frame in ("global", "logical") else None
    return Target(gx, gy, "global", round(best.confidence, 3),
                  best.source, best.label or name, best.window, rect)


# --------------------------------------------------------------- events

def emit_target(state, phase: str | None, target: Target | None = None,
                *, window: str = "", label: str = "",
                delivery: str = "") -> None:
    """W21 `cua.target` event (compositor-global px). phase None clears
    (`x`/`y` null). `delivery` (U5) names the channel the aim would /
    did use so the overlay can show when it escalates to the real
    pointer. Never raises; a state without emit_event is a no-op."""
    fn = getattr(state, "emit_event", None)
    if not callable(fn):
        return
    try:
        if target is None or phase is None:
            fn("cua.target", x=None, y=None)
            return
        fn("cua.target", x=target.x, y=target.y,
           window=window or target.window or "",
           label=label or target.label or "",
           confidence=target.confidence, phase=phase,
           delivery=delivery)
    except Exception:
        pass
