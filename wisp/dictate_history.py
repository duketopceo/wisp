import json
import os
import pathlib
import re
import threading
from datetime import datetime, timedelta, timezone

from . import config

FILE = config.DATA_DIR / "dictation-history.jsonl"
JOURNAL = config.DATA_DIR / "dictation-session.jsonl"
DEFAULT_MAX = 100
DEFAULT_DAYS = 7
_LOCK = threading.Lock()


def settings(cfg) -> dict:
    d = (cfg or {}).get("dictation", {}) or {}

    def num(key, default, hi):
        try:
            return max(1, min(int(d.get(key, default)), hi))
        except (TypeError, ValueError):
            return default
    return {"enabled": str(d.get("history", "true")).lower() != "false",
            "max": num("history_max", DEFAULT_MAX, 10000),
            "days": num("history_days", DEFAULT_DAYS, 3650)}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read(path=None) -> list:
    out = []
    try:
        lines = (path or FILE).read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("text"):
            out.append(rec)
    return out


def _write(recs: list, path=None) -> None:
    p = pathlib.Path(path or FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in recs))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _keep(recs: list, s: dict, now=None) -> list:
    cutoff = (now or _now()) - timedelta(days=s["days"])
    fresh = []
    for r in recs:
        try:
            at = datetime.fromisoformat(r.get("ts", ""))
        except ValueError:
            continue
        if at >= cutoff:
            fresh.append(r)
    return fresh[-s["max"]:]


def add(text: str, status: str, cfg=None, app: str = "", via: str = "",
        raw: str = "", note: str = "", path=None) -> dict | None:
    s = settings(cfg)
    text = (text or "").strip()
    if not s["enabled"] or not text:
        return None
    rec = {"ts": _now().isoformat(), "status": status, "text": text}
    for k, v in (("app", app), ("via", via), ("raw", raw if raw != text
                                                else ""), ("note", note)):
        if v:
            rec[k] = v
    try:
        with _LOCK:
            recs = _keep(_read(path) + [rec], s)
            _write(recs, path)
    except OSError:
        return None
    return rec


def entries(limit: int = 0, path=None) -> list:
    recs = list(reversed(_read(path)))
    return recs[:limit] if limit else recs


def get(index: int = 0, failed_only: bool = False, path=None):
    recs = entries(path=path)
    if failed_only:
        recs = [r for r in recs if r.get("status") in ("failed",
                                                       "recovered")]
    return recs[index] if 0 <= index < len(recs) else None


def mark(ts: str, status: str, path=None) -> None:
    with _LOCK:
        recs = _read(path)
        for r in recs:
            if r.get("ts") == ts:
                r["status"] = status
        _write(recs, path)


def clear(path=None, journal=None) -> int:
    n = len(_read(path))
    for p in (path or FILE, journal or JOURNAL):
        try:
            pathlib.Path(p).unlink()
        except OSError:
            pass
    return n


class Journal:

    def __init__(self, cfg=None, path=None, history=None):
        self.path = pathlib.Path(path or JOURNAL)
        self.history = history
        self.on = settings(cfg)["enabled"]
        self.cfg = cfg

    def start(self) -> None:
        if self.on:
            recover(self.cfg, self.path, self.history)

    def add(self, text: str) -> None:
        if not self.on or not (text or "").strip():
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT,
                         0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps({"ts": _now().isoformat(),
                                    "text": text.strip()}) + "\n")
        except OSError:
            pass

    def done(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


def recover(cfg=None, journal=None, history=None) -> str:
    p = pathlib.Path(journal or JOURNAL)
    try:
        lines = p.read_text().splitlines()
    except OSError:
        return ""
    parts = []
    for line in lines:
        try:
            parts.append(json.loads(line).get("text", ""))
        except ValueError:
            pass
    try:
        p.unlink()
    except OSError:
        pass
    text = " ".join(t for t in parts if t).strip()
    if text:
        add(text, "recovered", cfg, note="the recording was interrupted",
            path=history)
    return text


_FILLER = {"um", "uh", "umm", "uhh", "hmm", "mm", "mmm", "er", "erm",
           "ah", "eh", "huh", "hm"}
                                                                
_SILENCE = {"you", "thank you", "thanks for watching",
            "thank you for watching", "bye", "bye bye",
            "subtitles by the amara.org community"}
_WORD = re.compile(r"[\w']+", re.UNICODE)


def words(text: str) -> list:
    return [w.lower() for w in _WORD.findall(text or "")]


def is_silence(text: str) -> bool:
    ws = words(text)
    if not ws or all(w in _FILLER for w in ws):
        return True
    return " ".join(ws) in _SILENCE


def faithful(spoken: str, written: str, extra=()) -> bool:
    said = set(words(spoken)) | {w for e in extra for w in words(e)}
    new = [w for w in words(written) if w not in said]
    return len(new) <= max(2, len(words(spoken)) // 4)
