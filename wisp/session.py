import json
from datetime import datetime, timezone

from . import config


def append_turn(transcript: str, route: str = "", reply: str = "",
                result: str = "", path=config.SESSION_FILE,
                app: str = "") -> None:
    rec = {"ts": datetime.now(timezone.utc).isoformat(),
           "transcript": transcript, "route": route,
           "reply": reply, "result": result, "app": _norm_app(app)}
    try:
        from . import private
        with private.open_append(path) as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def _norm_app(app) -> str:
    return str(app or "").strip().lower()


def tail(n: int = 8, path=config.SESSION_FILE,
         app: str | None = None, cfg: dict | None = None) -> list[dict]:
    if ((cfg or {}).get("dev") or {}).get("run_id"):
        return []
    scoped = app is not None
    want = _norm_app(app)
                                                                     
    window = 262144 if scoped else 65536
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - window))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out = []
    for line in (lines if scoped else lines[-max(n * 2, 16):]):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue                         
        if not isinstance(rec, dict):
            continue
        if scoped and _norm_app(rec.get("app")) != want:
            continue
        out.append(rec)
    return out[-n:]


def _spoken_result(result: str) -> str:
    import re
    if not result:
        return ""
    m = re.match(r"^ACTED \(\d+ steps\):\s*(.*)", result, re.S)
    if m:
        return m.group(1).strip()
    m = re.match(r"^UNPROVEN \(\d+ steps\):\s*(.*)", result, re.S)
    if m:
        return "not confirmed: " + m.group(1).strip()
    m = re.match(r"^ASK_USER[ :]\s*(.*)", result, re.S)
    if m:
                                                                         
        return "asked: " + m.group(1).strip()
    if result.startswith(("SKIP", "ERROR", "ABORTED", "INTERRUPTED",
                          "STALLED")):
                                                                    
        cause = re.sub(r"^\w+\s*\((.*)\)\s*$", r"\1", result).strip()
        cause = cause.split(":", 1)[-1].strip()[:80] or "it failed"
        return "couldn't do that — " + cause
    return result


def as_text(turns: list[dict]) -> str:
    parts = []
    for t in turns:
        said = t.get("transcript", "")
        reply = t.get("reply") or _spoken_result(t.get("result", ""))
        if said:
            parts.append(f"user: {said}")
        if reply:
            parts.append(f"wisp: {reply}")
    return "\n".join(parts)


REPLY_JOIN_S = 5                                                        


def _when(ts):
    try:
        t = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def read_all(path=config.SESSION_FILE) -> list[dict]:
    from . import learn
    return [r for r in learn._read_jsonl(path) if isinstance(r, dict)]


def reply_for(transcript: str, result: str, ts: str,
              rows: list[dict]) -> str | None:
    at = _when(ts)
    if at is None:
        return None
    hits = []
    for r in rows:
        if r.get("transcript") != transcript or r.get("result") != result:
            continue
        when = _when(r.get("ts", ""))
        if when is not None and abs((when - at).total_seconds())\
                <= REPLY_JOIN_S:
            hits.append(r)
    return str(hits[0].get("reply") or "") if len(hits) == 1 else None
