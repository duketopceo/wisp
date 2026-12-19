import base64
import json
import os
import pathlib
import re
import shutil
import stat
import time
from datetime import datetime

from . import config, control, record, verify
from . import trace as _trace

SHOTS_DIR = config.DATA_DIR / "shots"

                                                                 
OBSERVE_BASE = 90000
OBSERVE_MAX = 32                                                           
IMG_CAP = 8 * 1024 * 1024                                               

_LIST_TIMEOUT_S = 3.0
_STATE_TIMEOUT_S = 8.0
_ZOOM_TIMEOUT_S = 5.0

                                                                   
_REGION_RE = re.compile(
    r"^\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*$")

                                                              
_B64_KEYS = ("image", "screenshot", "jpeg", "png", "data",
             "image_data", "bytes", "b64", "base64", "content")
_PATH_KEYS = ("file", "path", "file_path", "screenshot_file_path",
              "screenshot_path", "out", "output")


def observe(arg: str, cfg: dict | None = None) -> str:
    try:
        return capture(arg, cfg, rec_dir=_rec_dir())["result"]
    except Exception as e:
        return f"SKIP (observe failed: {str(e)[:160]})"


def capture(arg: str, cfg: dict | None = None, *, rec_dir=None,
            win=None, active=None, clients=None, monitors=None,
            cua_client=None) -> dict:
    cfg = cfg or {}
    arg = (arg or "").strip()
                                                                  
                                                              
    off, readable = verify.visible_deny(cfg, clients=clients,
                                        monitors=monitors)
    if not readable:
        return _denied("compositor window list unreadable")
    if off is not None:
        cls = off.get("class") or off.get("title") or "?"
        return _denied(f"deny-listed surface visible: {cls}")

    if win is None:
        win = control.focused_window(clients=clients, active=active,
                                     cua=cua_client)
    panel, region = arg, None
    m = _REGION_RE.match(arg)
    if m:
        panel, region = "", [int(v) for v in m.groups()]

                                                                      
    dst_dir, base = None, None

                                                        
    ch = control.channel(cfg, win)
    if ch is not None:
        win = ch[1]                                                 
        dst_dir, base = _dst(rec_dir)
        frame = _via_channel(ch[0], panel, dst_dir, base)
        if frame is not None:
            return _frame_ok(frame, dst_dir, "control", arg)

                                                                      
    c = cua_client if cua_client is not None else _cua_client()
    if c is not None and win is not None:
        if dst_dir is None:
            dst_dir, base = _dst(rec_dir)
        frame = _via_zoom(c, win, region, dst_dir, base)
        if frame is not None:
            return _frame_ok(frame, dst_dir, "zoom", arg)

    _drop_if_empty(dst_dir)
    why = ("no focused window — nothing to observe" if win is None
           else "channel and cua zoom both produced no frame")
    return {"result": f"SKIP (observe: {why})", "path": None,
            "turn_dir": None, "source": None, "suppressed": False}


def _via_channel(ep, panel: str, dst_dir, base: str):
    try:
        client = control.ControlClient(ep.host, ep.port)
    except (ValueError, OSError):
        return None
    try:
        try:
            res = client.screenshot(
                panel=panel, path=str(dst_dir / f"{base}.png"))
        finally:
            client.close()
    except control.ControlError:
        return None
    p = dst_dir / f"{base}.png"
                                                                       
                                                                     
    if _valid_frame_file(p):
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        return p
    try:
        p.unlink()
    except OSError:
        pass
    data = _image_bytes(res, dst_dir)
    return _write_frame(dst_dir, base, data) if data else None


def _valid_frame_file(p: pathlib.Path) -> bool:
    try:
        st = p.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode):                                  
        return False
    if st.st_size <= 0 or st.st_size > IMG_CAP:
        return False
    try:
        with p.open("rb") as f:
            return _looks_image(f.read(16))
    except OSError:
        return False


def _via_zoom(c, win, region, dst_dir, base: str):
    ent = _pick_window(c, win)
    if ent is None:
        return None
    wid = _int(ent.get("window_id"))
    pid = _int(ent.get("pid"))
    if pid is None:
        pid = _int((win or {}).get("pid"))
    if wid is None:
        return None
    st = _snapshot(c, pid, wid)
    if region is None:
        dims = _state_dims(st) or _win_dims(ent)
        if dims is None:
            b = (win or {}).get("bounds")
            if b:
                dims = (int(b[2]), int(b[3]))
        if not dims or dims[0] <= 0 or dims[1] <= 0:
            return None
        region = [0, 0, int(dims[0]), int(dims[1])]
    args = {"window_id": wid, "x1": int(region[0]),
            "y1": int(region[1]), "x2": int(region[2]),
            "y2": int(region[3])}
    if pid is not None:
        args["pid"] = pid
    res = None
    try:
        res = c.call("zoom", args, timeout=_ZOOM_TIMEOUT_S,
                     session=record.SESSION)
    except Exception as e:
        if "screenshot_context_missing" in str(e).lower():
            _snapshot(c, pid, wid)                                
            try:
                res = c.call("zoom", args, timeout=_ZOOM_TIMEOUT_S,
                             session=record.SESSION)
            except Exception:
                res = None
    data = _image_bytes(res, dst_dir)
    return _write_frame(dst_dir, base, data) if data else None


def _snapshot(c, pid, wid) -> dict:
    args = {"window_id": int(wid),
            "include_accessibility_tree": False,
            "include_screenshot": True}
    if pid is not None:
        args["pid"] = int(pid)
    try:
        r = c.call("get_window_state", args, timeout=_STATE_TIMEOUT_S,
                   session=record.SESSION)
        return r if isinstance(r, dict) else {}
    except Exception:
        return {}


def _pick_window(c, win) -> dict | None:
    if not isinstance(win, dict) or not win:
        return None
    try:
        res = c.call("list_windows", {}, timeout=_LIST_TIMEOUT_S,
                     session=record.SESSION)
    except Exception:
        return None
    wins = res.get("windows") if isinstance(res, dict) else res
    if not isinstance(wins, list):
        return None
    wins = [w for w in wins if isinstance(w, dict)]
    pid = _int((win or {}).get("pid"))
    if pid is not None:
        for w in wins:
            if _int(w.get("pid")) == pid:
                return w
    want = control._norm((win or {}).get("class") or "")\
        or control._norm((win or {}).get("title") or "")
    if want:
        for w in wins:
            have = (control._norm(w.get("class") or "") + " "
                    + control._norm(w.get("title") or "")).strip()
            if want in have or (have and have in want):
                return w
    b = (win or {}).get("bounds")
    if b:
        for w in wins:
            f = _win_frame(w)
            if f and all(abs(f[i] - b[i]) < 1.5 for i in range(4)):
                return w
    return None


def _frame_ok(frame, dst_dir, source: str, arg: str) -> dict:
    is_turn = dst_dir is not None\
        and bool(record._TURN_RE.match(dst_dir.name))
    if is_turn:
        keep = pathlib.Path(frame).name
        for p in list(dst_dir.iterdir()):
            if p.name == keep:
                continue
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                else:
                    p.unlink()
            except OSError:
                pass
        _write_meta(dst_dir, source, arg)
    return {"result": f"SHOT {frame}", "path": frame,
            "turn_dir": dst_dir if is_turn else None,
            "source": source, "suppressed": False}


def _denied(why: str) -> dict:
    return {"result": (f"SUPPRESSED ({why} — observation declined; "
                       "no frame captured)"),
            "path": None, "turn_dir": None, "source": None,
            "suppressed": True}


def _write_meta(d, source: str, arg: str) -> None:
    now = time.time()
    try:
        (d / "action.json").write_text(json.dumps({
            "tool": "observe",
            "args": {"session": record.SESSION,
                     **({"arg": arg} if arg else {})},
            "action_truth": {"effect": "delivered",
                             "route": f"observe:{source}",
                             "transport": source, "refusal": None},
            "ts": round(now, 3),
            "ms": int(time.monotonic() * 1000)},
            separators=(",", ":")))
        (d / "evidence.json").write_text(json.dumps({
            "kind": "observe", "source": source,
            "arg": arg[:200], "ts": round(now, 3)},
            separators=(",", ":")))
        for n in ("action.json", "evidence.json"):
            try:
                os.chmod(d / n, 0o600)
            except OSError:
                pass
    except OSError:
        pass


def _dst(rec_dir):
    if rec_dir is not None:
        d = _turn_dir(rec_dir)
        if d is not None:
            return d, "observe"
    out = pathlib.Path(SHOTS_DIR)
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    base = f"observe-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
    return out, base


def _turn_dir(rec_dir) -> pathlib.Path | None:
    root = pathlib.Path(rec_dir)
    for i in range(OBSERVE_BASE, OBSERVE_BASE + OBSERVE_MAX):
        d = root / f"turn-{i:05d}"
        try:
            d.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            continue                                           
        except OSError:
            return None
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass
        return d
    return None


def _drop_if_empty(d) -> None:
    try:
        if d is not None and record._TURN_RE.match(d.name):
            shutil.rmtree(d, ignore_errors=True)
            try:
                d.parent.rmdir()
            except OSError:
                pass
    except OSError:
        pass


def _img_ext(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:2] == b"\xff\xd8":
        return ".jpg"
    return ".png"                                                  


def _write_frame(dst_dir, base: str, data: bytes):
    if not data:
        return None
    p = dst_dir / f"{base}{_img_ext(data)}"
    try:
        p.write_bytes(data)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        return p
    except OSError:
        return None


def _rec_dir():
    try:
        turn = str(_trace.current() or "")
    except Exception:
        return None
    if not turn or turn == "sys":
        return None
    return pathlib.Path(record.REC_DIR) / turn


def _cua_client():
    try:
        return record._client(timeout_s=_STATE_TIMEOUT_S)
    except Exception:
        return None


_IMG_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff",
              b"GIF8", b"BM", b"RIFF")


def _looks_image(data: bytes) -> bool:
    return data.startswith(_IMG_MAGIC)


def _image_bytes(res, root=None) -> bytes | None:
    if not isinstance(res, dict):
        return None
    for k in _B64_KEYS:
        v = res.get(k)
        if isinstance(v, dict):
            data = _image_bytes(v, root)
            if data:
                return data
        elif isinstance(v, str) and v:
            if v.startswith("data:"):
                v = v.split(",", 1)[-1]
            if len(v) > IMG_CAP * 2:                                   
                continue
            try:
                data = base64.b64decode(v, validate=True)
            except (ValueError, TypeError):
                continue
            if 0 < len(data) <= IMG_CAP and _looks_image(data):
                return data
    if root is None:
        return None
    try:
        root_r = pathlib.Path(root).resolve()
    except OSError:
        return None
    for k in _PATH_KEYS:
        v = res.get(k)
        if not (isinstance(v, str) and v):
            continue
        try:
            rp = pathlib.Path(v).resolve()
        except (OSError, RuntimeError):
            continue
        if not rp.is_relative_to(root_r):
            continue                                              
        if not _valid_frame_file(rp):
            continue
        try:
            data = rp.read_bytes()
        except OSError:
            continue
        if 0 < len(data) <= IMG_CAP and _looks_image(data):
            return data
    return None


def _state_dims(res) -> tuple | None:
    if not isinstance(res, dict):
        return None
    for k in ("screenshot", "image", "capture", "shot"):
        v = res.get(k)
        if isinstance(v, dict):
            d = _wh(v)
            if d:
                return d
    d = _wh(res)
    if d:
        return d
    return _wh(res.get("window_bounds"))


def _wh(d) -> tuple | None:
    if not isinstance(d, dict):
        return None
    for kw, kh in (("width", "height"), ("w", "h")):
        w, h = _int(d.get(kw)), _int(d.get(kh))
        if w and h and w > 0 and h > 0:
            return w, h
    return None


def _win_frame(w: dict) -> tuple | None:
    f = w.get("frame") or w.get("bounds") or {}
    if not isinstance(f, dict):
        return None
    x, y = _int(f.get("x")), _int(f.get("y"))
    wd = _int(f.get("w")) or _int(f.get("width"))
    ht = _int(f.get("h")) or _int(f.get("height"))
    if x is None or y is None or not wd or not ht:
        return None
    return x, y, wd, ht


def _win_dims(w: dict) -> tuple | None:
    f = _win_frame(w)
    return (f[2], f[3]) if f else None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
