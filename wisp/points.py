from __future__ import annotations

import json
import math
import re
import shutil

MAX_POINTS = 32
MAX_DRAWINGS = 16                                        
MAX_LABEL = 80
MAX_TAG_PX = 65536                                                 
NO_LAYOUT_LOGICAL_CAP = 16384                                               
LOGICAL_MARGIN = 64                                                     


_DRAW_TAGS = {
    "[RING:": ("ring", ("x", "y", "r"), ("r",)),
    "[ARROW:": ("arrow", ("x1", "y1", "x2", "y2"), ()),
    "[HL:": ("hl", ("x", "y", "w", "h"), ("w", "h")),
}
_OPENERS = ("[POINT",) + tuple(_DRAW_TAGS)


def _next_opener(text: str, pos: int = 0) -> tuple[int, str]:
    best, found = -1, ""
    for op in _OPENERS:
        i = text.find(op, pos)
        if i >= 0 and (best < 0 or i < best):
            best, found = i, op
    return best, found


def _parse_drawing(opener: str, body: str) -> dict | None:
    kind, fields, positive = _DRAW_TAGS[opener]
    parts = body.split(",")
    if len(parts) != len(fields):
        return None
    try:
        vals = [int(v) for v in parts]
    except ValueError:
        return None
    if any(abs(v) > MAX_TAG_PX for v in vals):
        return None
    d = {"kind": kind, **dict(zip(fields, vals))}
    if any(d[f] <= 0 for f in positive):
        return None
    return d


def extract_marked(text: str) -> tuple[str, list[tuple[int, dict]]]:
    marks: list[tuple[int, dict]] = []
    points: list[dict] = []
    drawings = 0
    clean = []
    n = 0                           

    def keep(s: str) -> None:
        nonlocal n
        clean.append(s)
        n += len(s)

    def add(x, y, label) -> None:
        before = len(points)
        _add(points, x, y, label)
        if len(points) > before:
            marks.append((n, points[-1]))

    rest = text
    while True:
        i, op = _next_opener(rest)
        if i < 0:
            keep(rest)
            break
        keep(rest[:i])
        tag = rest[i:]
        if op != "[POINT":
            e = tag.find("]")
            if e < 0:
                keep(tag)                            
                break
            d = _parse_drawing(op, tag[len(op):e])
            if d is not None and drawings < MAX_DRAWINGS:
                drawings += 1
                marks.append((n, d))
            rest = tag[e + 1:]
            continue
                                                                
        nxt = tag[6:7]
        if nxt and nxt not in ": ]S":
            keep(tag[:6])
            rest = tag[6:]
            continue
        if tag.startswith("[POINTS"):
            e = tag.find("]]")
            if e < 0:
                keep(tag)                            
                break
            blob = tag[tag.find("[", 1):e + 1] if "[" in tag[1:e] else ""
            try:
                for p in json.loads(blob):
                    add(p.get("x"), p.get("y"), p.get("label", ""))
            except (json.JSONDecodeError, KeyError, TypeError,
                    ValueError, AttributeError, OverflowError,
                    RecursionError):
                pass
            rest = tag[e + 2:]
            continue
                           
        e = tag.find("]")
        if e < 0:
            keep(tag)                            
            break
        body = tag[6:e].lstrip(": ")
        coords, _, label = body.partition(":")
        xy = coords.split(",")
        if len(xy) >= 2:
            try:
                add(int(xy[0]), int(xy[1]), label)
            except (ValueError, TypeError):
                pass
        rest = tag[e + 1:]
    joined = "".join(clean)
    out = joined.strip()
    lead = len(joined) - len(joined.lstrip())
    return out, [(min(max(o - lead, 0), len(out)), p) for o, p in marks]


def extract(text: str) -> tuple[str, list[dict]]:
    clean, marks = extract_marked(text)
    return clean, [p for _, p in marks if "kind" not in p]


def strip_partial(text: str) -> str:
    pos = 0
    while True:
        i, op = _next_opener(text, pos)
        if i < 0:
            break
        tag = text[i:]
        if op == "[POINT":
            nxt = tag[6:7]
            if nxt and nxt not in ": ]S":
                pos = i + 6
                continue
            closer = "]]" if tag.startswith("[POINTS") else "]"
        else:
            closer = "]"
        e = tag.find(closer)
        if e < 0:
            return text[:i]
        pos = i + e + len(closer)
    for n in range(min(6, len(text)), 0, -1):
        if any(op.startswith(text[-n:]) for op in _OPENERS):
            return text[:-n]
    return text


extract_points = extract


def _scale_of(m: dict) -> float:
    try:
        v = float(m.get("scale", 1) or 1)
    except (TypeError, ValueError):
        return 1.0
    return v if math.isfinite(v) and v > 0 else 1.0


def monitor_at(x, y, mons) -> int | None:
    for i, m in enumerate(mons or [], 1):
        if not isinstance(m, dict):
            continue
        try:
            s = _scale_of(m)
            x0, y0 = m.get("x", 0), m.get("y", 0)
            if (x0 <= x < x0 + m.get("width", 0) / s
                    and y0 <= y < y0 + m.get("height", 0) / s):
                return i
        except TypeError:
            continue
    return None


def _split_screen_label(label, screen: int | None = None):
    lbl = str(label).strip()
    if screen is None and lbl:
        m = re.search(r":screen(\d{1,3})\s*$", lbl)
        if m:
            screen = int(m.group(1))
            lbl = lbl[:m.start()].strip()
    return lbl, screen


def _add(points: list, x, y, label, screen: int | None = None) -> None:
    if len(points) >= MAX_POINTS:
        return
    for v in (x, y):
        if isinstance(v, float) and not math.isfinite(v):
            return
    ix, iy = int(x), int(y)
    if abs(ix) > MAX_TAG_PX or abs(iy) > MAX_TAG_PX:
        return
    lbl, screen = _split_screen_label(label, screen)
    item = {"x": ix, "y": iy, "label": lbl[:MAX_LABEL]}
    if screen is not None:
        item["screen"] = int(screen)
    points.append(item)


def canvas_scale(mons: list[dict]) -> float:
    mons = [m for m in (mons or []) if isinstance(m, dict)]
    return max((_scale_of(m) for m in mons), default=1.0)


def raw_canvas_to_logical(x: float, y: float,
                          mons: list[dict]) -> tuple[float, float]:
    mons = [m for m in (mons or []) if isinstance(m, dict)]
    if not mons:
        return float(x), float(y)
    s = canvas_scale(mons)
    ox, oy, _, _ = logical_bbox(mons)
    return ox + x / s, oy + y / s


def logical_to_raw_canvas(x: float, y: float,
                          mons: list[dict]) -> tuple[float, float]:
    mons = [m for m in (mons or []) if isinstance(m, dict)]
    if not mons:
        return float(x), float(y)
    s = canvas_scale(mons)
    ox, oy, _, _ = logical_bbox(mons)
    return (x - ox) * s, (y - oy) * s


def round_px(v: float) -> int:
    return int(math.floor(v + 0.5))


def monitors() -> list[dict]:
    from . import platform
    return platform.monitors()


def logical_bbox(mons: list[dict]) -> tuple:
    if not mons:
        return 0, 0, 0, 0
    x0 = min(m.get("x", 0) for m in mons)
    y0 = min(m.get("y", 0) for m in mons)
    x1 = max(m.get("x", 0) + m.get("width", 0)
             / _scale_of(m) for m in mons)
    y1 = max(m.get("y", 0) + m.get("height", 0)
             / _scale_of(m) for m in mons)
    return int(x0), int(y0), round(x1 - x0), round(y1 - y0)


def on_screen(x: int, y: int, mons: list[dict], margin: int = 2) -> bool:
    if not mons:
        return True
    for m in mons:
        s = _scale_of(m)
        x0, y0 = m.get("x", 0), m.get("y", 0)
        w, h = m.get("width", 0) / s, m.get("height", 0) / s
        if (x0 - margin <= x < x0 + w + margin
                and y0 - margin <= y < y0 + h + margin):
            return True
    return False


def img_space_is_logical() -> bool:
    if shutil.which("magick"):
        return True
    return all(_scale_of(m) == 1.0
               for m in monitors())


SHOT_ORIGIN: tuple | None = None
"""Logical (x,y) origin of the most recent normalized screenshot —
set by the screenshot tool; falls back to the canvas bbox origin."""


def _focus_screen(mons: list[dict]) -> int | None:
    if len([m for m in (mons or []) if isinstance(m, dict)]) < 2:
        return None
    try:
        from . import platform
        n = (platform.active_window() or {}).get("monitor")
        return int(n) if n else None
    except Exception:
        return None


def _default_screen(items: list[dict], mons: list[dict]) -> list[dict]:
    focus = _focus_screen(mons)
    if focus is None:
        return items
    return [p if "screen" in p else {**p, "screen": focus} for p in items]


def _has_layout(mons: list[dict]) -> bool:
    return any(isinstance(m, dict) for m in (mons or []))


def _layout_box(mons: list[dict]) -> tuple[int, int, int, int]:
    mons = [m for m in (mons or []) if isinstance(m, dict)]
    if not mons:
        c = NO_LAYOUT_LOGICAL_CAP
        return -c, -c, c, c
    x, y, w, h = logical_bbox(mons)
    return x, y, x + w, y + h


def _clamp_logical(x: float, y: float, mons: list[dict]) -> tuple[int, int]:
    x0, y0, x1, y1 = _layout_box(mons)
    m = LOGICAL_MARGIN if _has_layout(mons) else 0
    return (round_px(min(max(x, x0 - m), x1 + m)),
            round_px(min(max(y, y0 - m), y1 + m)))


def canvas_to_logical(points_img: list[dict],
                      mons: list[dict]) -> list[dict]:
    if SHOT_ORIGIN is not None:
        ox, oy = SHOT_ORIGIN
    else:
        ox, oy, _, _ = logical_bbox(mons)
    out = []
    for p in points_img:
        cx, cy = _clamp_logical(p["x"] + ox, p["y"] + oy, mons)
        out.append({**p, "x": cx, "y": cy})
    return _default_screen(out, mons)


def to_logical(points_px: list[dict], mons: list[dict]) -> list[dict]:
    out = []
    for p in points_px:
        lx, ly = raw_canvas_to_logical(p["x"], p["y"], mons)
        cx, cy = _clamp_logical(lx, ly, mons)
        out.append({**p, "x": cx, "y": cy})
    return _default_screen(out, mons)


def _scaled(v: int, scale: float) -> int:
    return max(1, math.floor(v / scale + 0.5))


def drawings_to_logical(drawings_px: list[dict], mons: list[dict],
                        canvas: bool = False) -> list[dict]:
    conv = canvas_to_logical if canvas else to_logical
    bx0, by0, bx1, by1 = _layout_box(mons)
    extent = (max(bx1 - bx0, by1 - by0) if _has_layout(mons)
              else NO_LAYOUT_LOGICAL_CAP)
    out = []
    for d in drawings_px:
        kind = d.get("kind")
        if kind == "arrow":
            a, b = conv([{"x": d["x1"], "y": d["y1"]},
                         {"x": d["x2"], "y": d["y2"]}], mons)
            out.append({"kind": kind, "x1": a["x"], "y1": a["y"],
                        "x2": b["x"], "y2": b["y"]})
            continue
        if kind not in ("ring", "hl"):
            continue
        a = conv([{"x": d["x"], "y": d["y"]}], mons)[0]
        s = 1.0 if canvas else canvas_scale(mons)
        if kind == "ring":
            r = d["r"] if canvas else _scaled(d["r"], s)
            out.append({"kind": kind, "x": a["x"], "y": a["y"],
                        "r": min(r, extent)})
            continue
        w = d["w"] if canvas else _scaled(d["w"], s)
        h = d["h"] if canvas else _scaled(d["h"], s)
        rx0, ry0 = max(a["x"], bx0), max(a["y"], by0)
        rx1, ry1 = min(a["x"] + w, bx1), min(a["y"] + h, by1)
        if rx1 <= rx0 or ry1 <= ry0:
            continue
        out.append({"kind": kind, "x": rx0, "y": ry0,
                    "w": rx1 - rx0, "h": ry1 - ry0})
    return out
