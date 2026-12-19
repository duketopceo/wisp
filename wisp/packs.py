import hashlib
import hmac
import json
import os
import pathlib
import re
import shutil
import time
from datetime import datetime, timezone

from . import config, cua_safety, record, verify

SCHEMA = "wisp-capture-pack/v1"
PACKS_DIR = config.DATA_DIR / "packs"
SHOTS_DIR = config.DATA_DIR / "shots"

_TURN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
                                                                    
                                                  
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_MAX_TEXT = 1000
                                                                       
                                                                      
_KEYBOARD_TOOLS = {
    "type_text", "type", "input_text", "send_text", "send_keys",
    "key", "keys", "hotkey", "press", "fill", "post_send",
}
                                                                   
                                
_BENIGN_ARGS = {"session", "scope", "x", "y", "ms", "ts", "epoch"}
_CONTACT_MAX = 24                                 


def _num(v, default: int) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def settings(cfg: dict | None) -> dict:
    p = (cfg or {}).get("packs", {}) or {}
    return {
        "keep": _num(p.get("keep"), 200),
        "keep_days": _num(p.get("keep_days"), 30),
        "shots_keep": _num(p.get("shots_keep"), 100),
        "shots_keep_days": _num(p.get("shots_keep_days"), 30),
    }


def _clean(s) -> str:
    return _CTRL_RE.sub(" ", str(s))[:_MAX_TEXT]


def _deep_clean(obj):
    if isinstance(obj, str):
        return _clean(obj)
    if isinstance(obj, dict):
        return {k: _deep_clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_clean(v) for v in obj]
    return obj


def _json(path) -> dict | None:
    return record._read_action(pathlib.Path(path))


def _mk_0700(path: pathlib.Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def _salt() -> bytes:
    return cua_safety._SALT


def _redacted(text: str, salt: bytes) -> dict:
    return {"redacted": True, "len": len(text),
            "sha256": hmac.new(salt, text.encode("utf-8", "replace"),
                               hashlib.sha256).hexdigest()}


def _redact_args(tool: str, args, salt: bytes):
    if tool not in _KEYBOARD_TOOLS or not isinstance(args, dict):
        return args
    out = {}
    for k, v in args.items():
        if k in _BENIGN_ARGS or not isinstance(v, str) or not v:
            out[k] = v
        else:
            out[k] = _redacted(v, salt)
    return out


def _manifest_arg(tool: str, arg, salt: bytes):
    text = "" if arg is None else str(arg)
    if tool == "fill" and text:
        eq = text.find("=")
        sp = text.find(" ")
        cut = min(x for x in (eq, sp) if x >= 0) if eq >= 0 or sp >= 0\
            else -1
        if cut >= 0:
            head, tail = text[:cut], text[cut + 1:]
            if tail.strip():
                return {"target": _clean(head.strip()),
                        "value": _redacted(tail.strip(), salt)}
    if tool in _KEYBOARD_TOOLS and text:
        return _redacted(text, salt)
    return _clean(text)


_FILLED_RE = re.compile(r"^(FILLED\s+[^=]+)=", re.S)


def _manifest_result(tool: str, result, salt: bytes):
    text = _clean(result or "")[:300]
    if tool in _KEYBOARD_TOOLS:
        m = _FILLED_RE.match(text)
        if m:
            return m.group(1)                                        
        if "=" in text:
            return _redacted(text, salt)
    return text


def _redacted_action(src: pathlib.Path, salt: bytes) -> dict:
    d = _json(src)
    if not isinstance(d, dict):
        return {"unparseable": True}
    tool = str(d.get("tool") or "")
    if tool in _KEYBOARD_TOOLS:
        d = dict(d)
        d["args"] = _redact_args(tool, d.get("args"), salt)
                                                                
        for k in ("arg", "text", "keys"):
            if isinstance(d.get(k), str) and d[k]:
                d[k] = _redacted(d[k], salt)
    return d


def _turn_dirs(rec_dir) -> list:
    d = pathlib.Path(rec_dir) if rec_dir else None
    if d is None or not d.is_dir():
        return []
    try:
        return sorted(p for p in d.iterdir()
                      if p.is_dir() and record._TURN_RE.match(p.name))
    except OSError:
        return []


def _link_or_copy(src: pathlib.Path, dst: pathlib.Path) -> None:
    try:
        dst.unlink(missing_ok=True)
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _frame_kind(name: str) -> str:
    if name.startswith("observe") and name.endswith(
            (".png", ".jpg", ".jpeg")):
        return "observe"                                 
    if name.endswith(".png"):
        return "frame"
    if name.endswith("_state.json"):
        return "state"                                                  
    return "meta"


def _suppressed_out(name: str, kind: str) -> bool:
    return kind in ("frame", "observe", "state")\
        or name.startswith("control_")


def _collect_frames(pack: pathlib.Path, dirs: list,
                    salt: bytes) -> tuple:
    index, pngs = [], []
    for d in dirs:
        dst = pack / d.name
        dst.mkdir(mode=0o700, exist_ok=True)
        entry = {"dir": d.name, "bytes": 0, "files": []}
        suppressed = bool((_json(d / "evidence.json") or {})
                          .get("privacy_suppressed"))
        try:
            files = sorted(d.iterdir())
        except OSError:
            files = []
        for src in files:
            if src.is_dir():
                continue
            kind = _frame_kind(src.name)
            if kind == "meta" and src.name != "action.json"\
                    and src.suffix not in (".json", ".jsonl"):
                continue                                    
            if suppressed and _suppressed_out(src.name, kind):
                continue                                           
            out = dst / src.name
            try:
                if src.name == "action.json":
                                                                      
                    out.write_text(json.dumps(
                        _deep_clean(_redacted_action(src, salt)),
                        separators=(",", ":")))
                    os.chmod(out, 0o600)
                elif kind == "meta" and src.suffix == ".json":
                                                               
                                                                
                    red = _redacted_action(src, salt)
                    if "unparseable" in red:
                        _link_or_copy(src, out)
                    else:
                        out.write_text(json.dumps(
                            _deep_clean(red), separators=(",", ":")))
                        os.chmod(out, 0o600)
                else:
                    _link_or_copy(src, out)
                sz = out.stat().st_size
            except OSError:
                continue
            entry["bytes"] += sz
            entry["files"].append(
                {"name": src.name, "kind": kind, "bytes": sz})
            if kind in ("frame", "observe"):
                pngs.append(out)
        index.append(entry)
    return index, pngs


def _purge_suppressed(pack: pathlib.Path, dirs: list) -> dict:
    out = {}
    for d in dirs:
        evj = _json(d / "evidence.json") or {}
        if not evj.get("privacy_suppressed"):
            continue
        verify.suppress(d, (evj.get("suppression") or {}).get("reason")
                        or "deny interval (loop-stage)")
        pd = pack / d.name
        try:
            files = sorted(pd.iterdir())
        except OSError:
            continue
        for p in files:
            if not _suppressed_out(p.name, _frame_kind(p.name)):
                continue
            try:
                p.unlink()
                out.setdefault(d.name, set()).add(p.name)
            except OSError:
                pass
    return out


try:
    from PIL import Image as _Image
    _PIL = True
except ImportError:
    _PIL = False


def _montage_bin() -> list | None:
    m = shutil.which("montage")
    if m:
        return [m]
    if shutil.which("magick"):
        return ["magick", "montage"]
    return None


def _contact_pil(pngs: list, out: pathlib.Path) -> bool:
    thumb_w, thumb_h, gap, cols = 320, 240, 4, 4
    imgs = []
    for p in pngs[:_CONTACT_MAX]:
        try:
            with _Image.open(p) as im:
                im = im.convert("RGB")
                im.thumbnail((thumb_w, thumb_h))
                imgs.append(im.copy())
        except Exception:
            continue
    if not imgs:
        return False
    rows = (len(imgs) + cols - 1) // cols
    sheet = _Image.new("RGB",
                       (cols * thumb_w + (cols + 1) * gap,
                        rows * thumb_h + (rows + 1) * gap),
                       (24, 24, 24))
    for i, im in enumerate(imgs):
        x = gap + (i % cols) * (thumb_w + gap)
        y = gap + (i // cols) * (thumb_h + gap)
        sheet.paste(im, (x, y))
    try:
        sheet.save(out)
        return True
    except Exception:
        return False


def _contact_magick(pngs: list, out: pathlib.Path,
                    montage: list) -> bool:
    from . import cancel as _cancel
    cmd = montage + ["-tile", "4x", "-geometry", "320x240+4+4+2"]\
        + [str(p) for p in pngs[:_CONTACT_MAX]] + [str(out)]
    try:
        r = _cancel.run(cmd, capture_output=True, timeout=60)
        return r.returncode == 0 and out.exists()
    except Exception:
        return False


def _contact_sheet(pngs: list, out: pathlib.Path,
                   montage=None) -> dict:
    if not pngs:
        return {"file": None, "note": "no frames", "frames": 0}
    if _PIL and _contact_pil(pngs, out):
        return {"file": out.name, "backend": "pil",
                "frames": min(len(pngs), _CONTACT_MAX)}
    mb = montage if montage is not None else _montage_bin()
    if mb and _contact_magick(pngs, out, mb):
        return {"file": out.name, "backend": "montage",
                "frames": min(len(pngs), _CONTACT_MAX)}
    return {"file": None,
            "note": "no contact backend (no PIL, no ImageMagick)",
            "frames": 0}


def _actions_index(pack: pathlib.Path, steps: list,
                   salt: bytes) -> tuple:
    actions, stamps = [], []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        tdir = s.get("turn_dir")
        if not tdir and "verdict" not in s and "verify" not in s:
            continue
        a = {"tool": s.get("tool"),
             "arg": _manifest_arg(s.get("tool") or "", s.get("arg"),
                                  salt),
             "turn_dir": pathlib.Path(str(tdir)).name if tdir else None,
             "verdict": s.get("verdict")}
        v = s.get("verify")
        if isinstance(v, dict):
            v = dict(v)
            if v.get("evidence"):
                                                                     
                v["evidence"] = pathlib.Path(str(v["evidence"])).name
            a["verify"] = v
            a["verdict"] = v.get("verdict", a["verdict"])
        for k in ("route", "transport", "delivery"):
            if s.get(k):
                a[k] = s[k]
        if s.get("result"):
            a["result"] = _manifest_result(
                s.get("tool") or "", s["result"], salt)
        if tdir:
            aj = _json(pack / a["turn_dir"] / "action.json") or {}
            ts = record._action_ts(aj)
            if ts is not None:
                a["ts"] = ts
                stamps.append(ts)
        actions.append(a)
    verdicts = {}
    for a in actions:
        v = a.get("verdict") or "none"
        verdicts[v] = verdicts.get(v, 0) + 1
    return actions, verdicts, stamps


def _transcript(lines, now: float, t0) -> list:
    out = []
    for e in lines or []:
        if not isinstance(e, dict):
            continue
        text = _clean(e.get("text") or "")
        if not text:
            continue
        ts = e.get("ts")
        if not isinstance(ts, (int, float)) or isinstance(ts, bool):
            ts = t0 if e.get("role") == "user" and t0 else now
        out.append({"ts": round(float(ts), 3),
                    "role": _clean(e.get("role") or "note")[:16],
                    "text": text})
    return out


def _privacy_recheck(dirs: list, cfg: dict, clients, monitors) -> tuple:
    off, readable = verify.visible_deny(cfg, clients=clients,
                                        monitors=monitors)
    if not readable:
        why = "compositor window list unreadable"
        stage = "pack"
    elif off is not None:
        why = ("deny-listed surface visible: "
               + str(off.get("class") or off.get("title") or "?"))
        stage = "pack"
    else:
        why, stage = "", ""
    events = []
    if why:
        for d in dirs:
            ev = verify.suppress(d, why)
            events.append({"dir": d.name, "stage": stage, **ev})
        return True, events
                                                                      
                                                                      
    for d in dirs:
        evj = _json(d / "evidence.json") or {}
        sup = evj.get("suppression")
        if evj.get("privacy_suppressed"):
            ev = verify.suppress(
                d, (sup or {}).get("reason")
                or "deny interval (loop-stage)")
            ev = dict(ev, stage="loop")
            events.append({"dir": d.name, **ev})
    return bool(events), events


def write(turn: str, steps: list, cfg: dict | None = None, *,
          rec_dir=None, recorded: bool = False, transcript=None,
          session: str = "wisp", clients=None, monitors=None,
          root=None, rec_root=None, clean_rec: bool = True,
          contact=None) -> pathlib.Path | None:
    try:
        return _write(turn, steps, cfg, rec_dir=rec_dir,
                      recorded=recorded, transcript=transcript,
                      session=session, clients=clients,
                      monitors=monitors, root=root, rec_root=rec_root,
                      clean_rec=clean_rec, contact=contact)
    except Exception as e:
                                                                   
                                                                      
        try:
            from . import trace as _trace
            _trace.emit(str(turn or "") or _trace.current(),
                        "pack_unavailable", "rec",
                        {"detail": str(e)[:200]})
        except Exception:
            pass
        return None


def _write(turn, steps, cfg, *, rec_dir, recorded, transcript, session,
           clients, monitors, root, rec_root, clean_rec, contact):
    turn = str(turn or "")
    if not turn or turn == "sys" or not _TURN_ID_RE.match(turn):
        return None
    cfg = cfg or {}
    dirs = _turn_dirs(rec_dir)
    if not dirs and not recorded\
            and not any(isinstance(s, dict) and s.get("turn_dir")
                        for s in (steps or [])):
        return None
    now = time.time()
    salt = _salt()

                                                                      
    suppressed, events = _privacy_recheck(dirs, cfg, clients, monitors)

    root = pathlib.Path(root) if root else pathlib.Path(PACKS_DIR)
    _mk_0700(root)
    pack = root / turn
    _mk_0700(pack)

    index, pngs = _collect_frames(pack, dirs, salt)
    purged = _purge_suppressed(pack, dirs)
    if purged:
                                                                   
                                                                     
        for e in index:
            drop = purged.get(e["dir"], set())
            if not drop:
                continue
            kept = [f for f in e["files"] if f["name"] not in drop]
            e["bytes"] -= sum(f["bytes"] for f in e["files"]
                              if f["name"] in drop)
            e["files"] = kept
        pngs = [p for p in pngs if p.exists()]
    actions, verdicts, stamps = _actions_index(pack, steps or [], salt)
    t0 = min(stamps) if stamps else None
    lines = _transcript(transcript, now, t0)
    contact = contact if contact is not None else\
        _contact_sheet(pngs, pack / "contact.png")

    manifest = {
        "schema": SCHEMA,
        "turn": turn,
        "session": session or "wisp",
        "ts": round(now, 3),
        "created": datetime.now(timezone.utc).isoformat(),
        "transcript": lines,
        "actions": actions,
        "frames": index,
        "frame_count": sum(
            1 for e in index for f in e["files"]
            if f["kind"] in ("frame", "observe")),
        "verdicts": verdicts,
        "privacy_suppressed": bool(suppressed),
        "privacy": {"suppressed": bool(suppressed), "events": events},
        "contact": contact,
    }
    manifest = _deep_clean(manifest)
    tmp = pack / ".manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False,
                              separators=(",", ":")))
    os.chmod(tmp, 0o600)
    os.replace(tmp, pack / "manifest.json")
    _emit_pack(turn, manifest)
                                                                      
    for s in steps or []:
        if isinstance(s, dict) and "verdict" in s:
            s["pack"] = f"packs/{turn}"

    if clean_rec:
        td = pathlib.Path(rec_dir) if rec_dir else None
        if td is not None and td.is_dir() and not td.is_symlink():
            try:
                shutil.rmtree(td)
            except OSError:
                pass
    maintenance(cfg, rec_root=rec_root, min_gap=_MAINT_GAP_S)
    return pack


def _emit_pack(turn: str, manifest: dict) -> None:
    try:
        from . import trace as _trace
        _trace.emit(turn or _trace.current(), "pack", "rec", {
            "dir": f"packs/{turn}",
            "frames": manifest.get("frame_count", 0),
            "actions": len(manifest.get("actions") or []),
            "verdicts": manifest.get("verdicts"),
            "suppressed": manifest.get("privacy_suppressed")})
    except Exception:
        pass


def _entry_ts(path: pathlib.Path) -> float:
    if path.is_dir():
        m = _json(path / "manifest.json")
        if m:
            ts = m.get("ts")
            if isinstance(ts, (int, float)) and not isinstance(ts, bool):
                return float(ts)
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _evict(root, keep: int, keep_days: int, now: float,
           rec_root=None) -> dict:
    root = pathlib.Path(root)
    out = {"removed": [], "rec_removed": []}
    try:
        kids = [p for p in root.iterdir()
                if not p.name.startswith(".")]
    except OSError:
        return out
    if keep_days > 0 or keep > 0:
        entries = sorted(((p, _entry_ts(p)) for p in kids),
                         key=lambda kv: kv[1], reverse=True)
        drop = set()
        if keep_days > 0:
            cutoff = now - keep_days * 86400
            for p, ts in entries:
                if ts < cutoff:
                    drop.add(p)
        if keep > 0:
            alive = [(p, ts) for p, ts in entries if p not in drop]
            for p, _ts in alive[keep:]:
                drop.add(p)
        for p in sorted(drop):
            try:
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p)
                else:
                    p.unlink()
                out["removed"].append(p.name)
            except OSError:
                continue
            if rec_root is not None:
                rec = pathlib.Path(rec_root) / p.name
                try:
                    if rec.is_dir():
                        shutil.rmtree(rec)
                        out["rec_removed"].append(p.name)
                except OSError:
                    pass
    return out


_MAINT_GAP_S = 120.0                                              
                                                                      
                                                      
_maint_at = 0.0


def maintenance(cfg: dict | None = None, *, now: float | None = None,
                rec_root=None, min_gap: float = 0.0) -> dict:
    global _maint_at
    if min_gap > 0 and time.monotonic() - _maint_at < min_gap:
        return {}
    _maint_at = time.monotonic()
    st = settings(cfg)
    rr = rec_root if rec_root is not None else record.REC_DIR
    return {
        "packs": _evict(PACKS_DIR, st["keep"], st["keep_days"],
                        now or time.time(), rec_root=rr),
        "shots": _evict(SHOTS_DIR, st["shots_keep"],
                        st["shots_keep_days"], now or time.time()),
    }


def list_packs(root=None) -> list:
    root = pathlib.Path(root) if root else pathlib.Path(PACKS_DIR)
    try:
        kids = [p for p in root.iterdir() if p.is_dir()]
    except OSError:
        return []
    rows = []
    for p in kids:
        m = _json(p / "manifest.json")
        if not m:
            continue
        contact = m.get("contact") or {}
        rows.append({
            "turn": m.get("turn") or p.name,
            "ts": m.get("ts") or _entry_ts(p),
            "actions": len(m.get("actions") or []),
            "verdicts": m.get("verdicts") or {},
            "frames": m.get("frame_count") or 0,
            "suppressed": bool(m.get("privacy_suppressed")),
            "contact": contact.get("file"),
            "path": str(p)})
    rows.sort(key=lambda r: r.get("ts") or 0, reverse=True)
    return rows


def manifest(turn: str, *, full: bool = False, root=None) -> dict | None:
    full = full is True                                                
    """One pack's manifest for IPC. Without `full` the transcript lines
    and the *_state.json file entries (AT-SPI dumps — same sensitivity
    class as transcript text) are stripped; the files stay on disk."""
    root = pathlib.Path(root) if root else pathlib.Path(PACKS_DIR)
    m = _json(root / str(turn) / "manifest.json")
    if m is None:
        return None
    m = dict(m)
    m["path"] = str(root / str(turn))
    if full:
        return m
    lines = m.get("transcript") or []
    m["transcript"] = []
    m["transcript_lines"] = len(lines)
    if lines:
        m["transcript_gated"] = "--full"
    states = 0
    for e in m.get("frames") or []:
        keep = [f for f in e.get("files", [])
                if f.get("kind") != "state"]
        states += len(e.get("files", [])) - len(keep)
        e["files"] = keep
    if states:
        m["state_dumps_gated"] = "--full"
    return m


def captures_response(cmd: dict, root=None) -> dict:
    turn = str(cmd.get("turn") or "").strip()
    if turn:
        if not _TURN_ID_RE.match(turn):
            return {"ok": False, "error": "bad_turn"}
                                                                   
                                       
        m = manifest(turn, full=cmd.get("full") is True, root=root)
        if m is None:
            return {"ok": False, "error": "no_such_pack"}
        return {"ok": True, "manifest": m}
    return {"ok": True, "packs": list_packs(root=root)}
