from __future__ import annotations

import os
import pathlib
import re
import threading
from typing import Any

                                                           
PLAN_MARKERS = ("now", "pick", "needs")
                                                            
LINE_KINDS = frozenset({"tiles", "ticket", "ask", "question", "image",
                       "model"})
                             
BLOCK_KINDS = frozenset({"letter", "chart", "sketch"})
                                        
KNOWN_KINDS = LINE_KINDS | BLOCK_KINDS

_PLAN_RE = re.compile(
    r"\{(?P<marker>now|pick|needs)\}(?:\s+(?P<body>[^\n{]*))?",
    re.IGNORECASE)
_OPEN_LINE_RE = re.compile(
    r"^::(?P<kind>[A-Za-z_][\w-]*)(?P<attrs>\[[^\]]*\])?\s*$")
_OPEN_BLOCK_RE = re.compile(
    r"^:::(?P<kind>[A-Za-z_][\w-]*)\s*$")
_CLOSE_BLOCK_RE = re.compile(r"^:::\s*$")
_CLOSE_LINE_RE = re.compile(r"^::\s*$")
_ATTR_RE = re.compile(r"([A-Za-z_][\w-]*)\s*=\s*([^,\]]+)")
_SAFE_CONV = re.compile(r"[^A-Za-z0-9._-]+")
                                                                                          
                                           
_IMAGE_LINE_RE = re.compile(
    r"^::(?:image|model)\b[^\n]*(?:\n(?!::)[^\n]*)*(?:\n::[ \t]*$)?",
    re.IGNORECASE | re.M)
                                                                           
_PAPER_HINT_RE = re.compile(r"^:{2,3}[A-Za-z_]", re.M)


def notes_dir(root: pathlib.Path | None = None) -> pathlib.Path:
    if root is not None:
        return pathlib.Path(root)
    env = os.environ.get("WISP_NOTES_DIR")
    if env:
        return pathlib.Path(env)
    base = os.environ.get("XDG_STATE_HOME")
    if not base:
        base = str(pathlib.Path.home() / ".local" / "state")
    return pathlib.Path(base) / "wisp" / "notes"


def safe_conv_id(conv_id: str | None) -> str:
    raw = (conv_id or "").strip() or "current"
    cleaned = _SAFE_CONV.sub("-", raw).strip(".-") or "current"
    return cleaned[:120]


def note_path(conv_id: str | None = None, *,
              root: pathlib.Path | None = None) -> pathlib.Path:
    return notes_dir(root) / f"{safe_conv_id(conv_id)}.md"


def _parse_attrs(blob: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not blob:
        return out
    inner = blob.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    for m in _ATTR_RE.finditer(inner):
        out[m.group(1).lower()] = m.group(2).strip().strip("\"'")
    return out


def _obj(kind: str, body: str = "", *, attrs: dict | None = None,
         items: list | None = None) -> dict:
    o: dict[str, Any] = {"kind": kind, "body": body, "attrs": dict(attrs or {})}
    if items is not None:
        o["items"] = list(items)
    return o


def _tiles_items(body: str) -> list[str]:
    items = []
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith(("-", "*", "•")):
            s = s[1:].strip()
        items.append(s)
    return items


def parse(text: str) -> dict:
    raw = text if isinstance(text, str) else ""
    objects: list[dict] = []
    plan: list[dict] = []
    prose: list[str] = []

    def flush_prose() -> None:
        body = "\n".join(prose).strip()
        prose.clear()
        if body:
            objects.append(_obj("letter", body))

    def take_plan(chunk: str) -> str:
        parts: list[str] = []
        pos = 0
        for m in _PLAN_RE.finditer(chunk):
            parts.append(chunk[pos:m.start()])
            plan.append({
                "marker": m.group("marker").lower(),
                "text": (m.group("body") or "").strip(),
            })
            pos = m.end()
        parts.append(chunk[pos:])
        return "".join(parts)

    lines = raw.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        bm = _OPEN_BLOCK_RE.match(line)
        if bm:
            flush_prose()
            kind = bm.group("kind").lower()
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                if _CLOSE_BLOCK_RE.match(lines[i]):
                    closed = True
                    i += 1
                    break
                buf.append(lines[i])
                i += 1
            body = take_plan("\n".join(buf)).strip()
            if kind in BLOCK_KINDS and closed:
                objects.append(_obj(kind, body))
            else:
                                                                    
                fallback = body or take_plan(line).strip()
                if not closed and buf:
                                                                     
                    fallback = take_plan(
                        "\n".join([line] + buf)).strip()
                if fallback:
                    objects.append(_obj("letter", fallback))
            continue

        lm = _OPEN_LINE_RE.match(line)
        if lm:
            flush_prose()
            kind = lm.group("kind").lower()
            attrs = _parse_attrs(lm.group("attrs") or "")
            i += 1
            buf = []
            while i < n:
                if _CLOSE_LINE_RE.match(lines[i])\
                        or _OPEN_LINE_RE.match(lines[i])\
                        or _OPEN_BLOCK_RE.match(lines[i]):
                    if _CLOSE_LINE_RE.match(lines[i]):
                        i += 1
                    break
                buf.append(lines[i])
                i += 1
            body = take_plan("\n".join(buf)).strip()
            if kind in LINE_KINDS:
                if kind == "tiles":
                    objects.append(_obj(
                        "tiles", body, attrs=attrs,
                        items=_tiles_items(body)))
                else:
                    objects.append(_obj(kind, body, attrs=attrs))
            else:
                                                    
                label = f"::{kind}"
                if attrs:
                    label += "[" + ",".join(
                        f"{k}={v}" for k, v in attrs.items()) + "]"
                fallback = (body or label).strip()
                if fallback:
                    objects.append(_obj("letter", fallback))
            continue

                                                   
        leftover = take_plan(line)
        prose.append(leftover)
        i += 1

    flush_prose()
    return {"objects": objects, "plan": plan, "raw": raw}


def looks_like_paper(text: str) -> bool:
    if not text:
        return False
    return bool(_PAPER_HINT_RE.search(text) or _PLAN_RE.search(text))


def render_text(parsed: dict | None, *, include_plan: bool | None = None,
                closed: bool = False) -> str:
    if not parsed:
        return ""
    show_plan = (not closed) if include_plan is None else include_plan
    lines: list[str] = []
    if show_plan:
        for step in parsed.get("plan") or []:
            marker = step.get("marker", "now")
            body = (step.get("text") or "").strip()
            lines.append(f"[{marker}] {body}".rstrip())
        if lines and (parsed.get("objects") or []):
            lines.append("")
    for obj in parsed.get("objects") or []:
        kind = obj.get("kind") or "letter"
        body = (obj.get("body") or "").strip()
        attrs = obj.get("attrs") or {}
        if kind == "tiles":
            items = obj.get("items") or _tiles_items(body)
            if items:
                lines.extend(f"• {it}" for it in items)
            elif body:
                lines.append(body)
        elif kind == "ticket":
            tag = attrs.get("status") or attrs.get("id") or "ticket"
            lines.append(f"[{tag}] {body}".rstrip())
        elif kind in ("ask", "question"):
            lines.append(f"? {body}".rstrip())
        elif kind == "image":
            img = obj.get("image") or {}
            alt = attrs.get("alt") or body or "picture"
            src = img.get("source") or attrs.get("url") or ""
            lines.append(f"(image) {alt}" + (f" - {src}" if src else ""))
        elif kind in ("chart", "sketch"):
                                                      
            label = "chart" if kind == "chart" else "sketch"
            lines.append(f"({label}) {body}".rstrip() if body
                         else f"({label})")
        else:
            if body:
                lines.append(body)
    return "\n".join(lines).strip()


def _image_state(obj: dict, cfg=None) -> dict:
    from .tools import imagefetch
    url = (obj.get("attrs") or {}).get("url", "")
    st = {"url": url, "status": "loading", "local": "", "source": url,
          "host": "", "w": 0, "h": 0, "reason": ""}
    try:
        st["host"] = imagefetch.check_url(url, cfg)
    except imagefetch.ImageRefused as e:
        st.update(status="refused", reason=str(e))
        return st
    have = imagefetch.lookup(url)
    if have:
        st.update(status="ready", local=have["path"], w=have.get("w", 0),
                  h=have.get("h", 0), source=have.get("source", url))
    return st


def _model_state(obj: dict, cfg=None) -> dict:
    from .tools import modelfetch
    url = (obj.get("attrs") or {}).get("url", "")
    st = {"url": url, "status": "loading", "title": "", "parts": [],
          "source": url, "host": "", "reason": ""}
    try:
        st["host"] = modelfetch.check_url(url, cfg)
    except modelfetch.ModelRefused as e:
        st.update(status="refused", reason=str(e))
        return st
    have = modelfetch.lookup(url)
    if have:
        st.update(status="ready", title=have.get("title", ""),
                  parts=have["parts"], source=have.get("source", url))
    return st


def _decorate(objects: list, cfg=None) -> list:
    out = []
    for o in objects:
        if o.get("kind") == "image":
            o = dict(o, image=_image_state(o, cfg))
        elif o.get("kind") == "model":
            o = dict(o, model=_model_state(o, cfg))
        out.append(o)
    return out


def _cfg():
    try:
        from . import config
        return config.load_config()
    except Exception:
        return {}


def refusals(payload: dict | None) -> list:
    out = []
    for o in (payload or {}).get("objects") or []:
        img = o.get("image") or o.get("model") or {}
        if o.get("kind") in ("image", "model")\
                and img.get("status") == "refused"\
                and img.get("reason") and img["reason"] not in out:
            out.append(img["reason"])
    return out


_OPEN_IMAGE_TAIL = re.compile(r"(?:^|\n)::[^\n]*$")


def strip_image_lines(text: str, partial: bool = False) -> str:
    if not isinstance(text, str) or "::" not in text:
        return text
    out = _IMAGE_LINE_RE.sub("", text)
    if partial:
        out = _OPEN_IMAGE_TAIL.sub("", out)
    return out.strip() if out != text else text


def _payload(conv_id: str, path: pathlib.Path, parsed: dict, *,
             closed: bool, cfg=None) -> dict:
    objs = list(parsed.get("objects") or [])
    if any(o.get("kind") in ("image", "model") for o in objs):
        objs = _decorate(objs, cfg if cfg is not None else _cfg())
    return {
        "conv_id": safe_conv_id(conv_id),
        "path": str(path),
        "raw": parsed.get("raw", ""),
        "objects": objs,
        "plan": [] if closed else list(parsed.get("plan") or []),
        "closed": bool(closed),
        "rendered": render_text(parsed, closed=closed),
    }


class NotePad:

    def __init__(self, conv_id: str | None = None, *, bus=None,
                 turn_id: str | None = None,
                 root: pathlib.Path | None = None, cfg: dict | None = None,
                 fetch=None, spawn=None, fetch_model=None):
        self._cfg = cfg
        self._fetch = fetch                                           
        self._fetch_model = fetch_model                            
        self._spawn = spawn                                           
        self.conv_id = safe_conv_id(conv_id)
        self.path = note_path(self.conv_id, root=root)
        self._bus = bus
        self._turn_id = turn_id
        self._lock = threading.Lock()
        self._closed = False
        self._parsed: dict = {"objects": [], "plan": [], "raw": ""}

    def read(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def set(self, text: str) -> dict:
        return self._write(text if isinstance(text, str) else "",
                           closed=False)

    def patch(self, text: str) -> dict:
        return self.set(text)

    def close(self) -> dict:
        with self._lock:
            raw = self._parsed.get("raw") or self.read()
            parsed = parse(raw) if raw else self._parsed
            self._parsed = parsed
            self._closed = True
            payload = _payload(self.conv_id, self.path, parsed, closed=True)
        self._publish(payload)
        return payload

    def _write(self, text: str, *, closed: bool) -> dict:
        parsed = parse(text)
        with self._lock:
            data = text if text.endswith("\n") or text == "" else text + "\n"
                                                                        
                                                                           
            _atomic_write_text(self.path, data)
            self._parsed = parsed
            self._closed = closed
            payload = _payload(self.conv_id, self.path, parsed,
                               closed=closed, cfg=self._cfg)
        self._publish(payload)
        self._start_fetches(parsed, payload)
        return payload

    def _start_fetches(self, parsed: dict, payload: dict) -> None:
        urls, models = [], []
        for o in payload.get("objects") or []:
            kind = o.get("kind")
            img = o.get("image") or o.get("model") or {}
            if kind in ("image", "model") and img.get("status") == "loading":
                bucket = urls if kind == "image" else models
                if img["url"] not in bucket:
                    bucket.append(img["url"])
        if not urls and not models:
            return

        def work():
            from .tools import imagefetch, modelfetch
            fetch = self._fetch or imagefetch.fetch
            got = False
            for u in urls:
                try:
                    fetch(u, self._cfg if self._cfg is not None
                          else _cfg())
                    got = True
                except (imagefetch.ImageRefused, imagefetch.ImageFailed,
                        OSError, ValueError):
                    pass
            for u in models:
                try:
                    (self._fetch_model or modelfetch.fetch)(
                        u, self._cfg if self._cfg is not None else _cfg())
                    got = True
                except (modelfetch.ModelRefused, modelfetch.ModelFailed,
                        OSError, ValueError):
                    pass
            with self._lock:
                if self._parsed is not parsed:                       
                    return
                                                                          
                                                                   
                live = _note_snap(self._bus)
                if isinstance(live, dict) and live.get("conv_id") not in (
                        None, self.conv_id):
                    return
                closed = bool(live.get("closed"))\
                    if isinstance(live, dict) else self._closed
                payload2 = _payload(self.conv_id, self.path, parsed,
                                    closed=closed, cfg=self._cfg)
            if got:
                self._publish(payload2)
        if self._spawn is not None:
            self._spawn(work)
        else:
            threading.Thread(target=work, daemon=True).start()

    def _publish(self, payload: dict) -> None:
        bus = self._bus
        if bus is None:
            return
        try:
            bus.emit_event("note_changed", **payload)
        except (OSError, TypeError, AttributeError, ValueError, KeyError):
            pass
                                                                      
                                                             
        try:
            if self._turn_id is not None and hasattr(bus, "publish"):
                bus.publish(self._turn_id, note=payload)
            elif hasattr(bus, "publish"):
                bus.publish(None, note=payload)
            elif hasattr(bus, "transition"):
                                                          
                bus.transition(getattr(bus, "status", "idle"), note=payload)
        except (OSError, TypeError, AttributeError, ValueError, KeyError):
            pass


def _atomic_write_text(path: pathlib.Path, data: str) -> None:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            fd = -1                  
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
                                               
    dir_fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _note_snap(bus=None, state=None) -> dict | None:
    for src in (state, bus):
        if src is None:
            continue
        try:
            n = getattr(src, "note", None)
            if isinstance(n, dict) and ("conv_id" in n or "objects" in n):
                return n
            if hasattr(src, "snapshot"):
                full = src.snapshot() or {}
                n = full.get("note") if isinstance(full, dict) else None
                if isinstance(n, dict):
                    return n
        except (OSError, TypeError, AttributeError, ValueError, KeyError):
            continue
    return None


def live_conv_id(bus=None, state=None,
                 conv_id: str | None = None) -> str:
    if conv_id:
        return safe_conv_id(conv_id)
    snap = _note_snap(bus, state)
    if isinstance(snap, dict):
        cid = snap.get("conv_id")
        if cid and not snap.get("closed"):
            return safe_conv_id(cid)
    return "current"


def current_note(*, root: pathlib.Path | None = None,
                 conv_id: str | None = None) -> dict | None:
    path = note_path(conv_id, root=root)
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    parsed = parse(raw)
    return _payload(safe_conv_id(conv_id), path, parsed, closed=False)


def publish_from_text(text: str, *, bus=None, turn_id: str | None = None,
                      conv_id: str | None = None,
                      root: pathlib.Path | None = None,
                      state=None, cfg: dict | None = None,
                      fetch=None, spawn=None) -> dict | None:
    if not looks_like_paper(text):
        return None
    cid = live_conv_id(bus, state, conv_id)
    pad = NotePad(cid, bus=bus, turn_id=turn_id, root=root, cfg=cfg,
                  fetch=fetch, spawn=spawn)
    return pad.set(text)


def close_live(bus=None, *, turn_id: str | None = None,
               conv_id: str | None = None,
               root: pathlib.Path | None = None,
               state=None) -> dict | None:
    snap = _note_snap(bus, state)
    if isinstance(snap, dict) and snap.get("closed"):
                                                                     
        return snap
    if not isinstance(snap, dict) and conv_id is None:
                                                               
        return None
    cid = live_conv_id(bus, state, conv_id or (
        snap.get("conv_id") if isinstance(snap, dict) else None))
    pad = NotePad(cid, bus=bus or state, turn_id=turn_id, root=root)
    if not pad.path.exists() and not isinstance(snap, dict):
        return None
    if isinstance(snap, dict) and snap.get("raw") and not pad.path.exists():
                                                                      
        parsed = parse(snap.get("raw") or "")
        payload = _payload(cid, pad.path, parsed, closed=True)
        pad._parsed = parsed
        pad._closed = True
        pad._publish(payload)
        return payload
    return pad.close()
