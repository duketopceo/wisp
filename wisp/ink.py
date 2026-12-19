import base64
import io
import zlib

LIGHT_BELOW = 0.179                                                  
POINT_BOX = 40                                                          


def stroke_seed(turn, index: int) -> int:
    return zlib.crc32(f"{turn}:{index}".encode()) & 0xFFFFFFFF


def _channel(v: float) -> float:
    c = max(0.0, min(255.0, v)) / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(r: float, g: float, b: float) -> float:
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def tone(lum: float) -> str:
    return "dark" if lum < LIGHT_BELOW else "light"


def text_on(lum: float) -> str:
    return "light" if lum < LIGHT_BELOW else "dark"


def mean_luminance(img, box) -> float | None:
    x, y, w, h = box
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(img.width, int(x + w + 0.999)), min(img.height,
                                                       int(y + h + 0.999))
    if x1 <= x0 or y1 <= y0:
        return None
    from PIL import Image
    px = img.convert("RGB").crop((x0, y0, x1, y1))
    side = (min(px.width, 48), min(px.height, 48))                               
    if side != px.size:
        px = px.resize(side, Image.BOX)
    data = px.tobytes()
    n = len(data) // 3
    total = sum(luminance(data[i], data[i + 1], data[i + 2])
                for i in range(0, n * 3, 3))
    return total / n if n else None


def box_for(mark: dict):
    kind = mark.get("kind")
    try:
        if kind == "ring":
            r = float(mark["r"])
            return (mark["x"] - r, mark["y"] - r, 2 * r, 2 * r)
        if kind == "hl":
            return (mark["x"], mark["y"], mark["w"], mark["h"])
        if kind == "arrow":
            s = POINT_BOX
            return (mark["x2"] - s / 2, mark["y2"] - s / 2, s, s)
        if "x" in mark and "y" in mark:
            s = POINT_BOX
            return (mark["x"] - s / 2, mark["y"] - s / 2, s, s)
    except (KeyError, TypeError, ValueError):
        return None
    return None


def open_image(shot_b64: str | None):
    if not shot_b64:
        return None
    try:
        from PIL import Image
        data = shot_b64.split(",", 1)[1] if shot_b64.startswith("data:")\
            else shot_b64
        img = Image.open(io.BytesIO(base64.b64decode(data)))
        img.load()
        return img
    except Exception:
        return None


def tones_for(img, marks: list) -> list:
    out = []
    for m in marks:
        box = box_for(m) if img is not None else None
        lum = mean_luminance(img, box) if box else None
        out.append(tone(lum) if lum is not None else "")
    return out
