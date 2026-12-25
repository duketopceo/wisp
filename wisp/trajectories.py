import json
import pathlib
import re
from datetime import datetime, timezone

from . import config, framing

FILE = config.DATA_DIR / "trajectories.jsonl"
MAX_BYTES = 2 * 1024 * 1024

_WORDS = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set:
    return set(_WORDS.findall((text or "").lower()))


def _step_out(s: dict, pack=None) -> dict:
    out = {"tool": s.get("tool"), "arg": s.get("arg", "")[:80],
           "result": s.get("result", "")[:80]}
    vd = s.get("verify")
    vd = vd if isinstance(vd, dict) else {}
    if s.get("verdict") is not None:
        out["verdict"] = str(s["verdict"])[:24]
    src = s.get("verify_source") or vd.get("source")
    if src:
        out["verify_source"] = str(src)[:24]
    corr = s.get("corroborated")
    if corr is None:
        corr = vd.get("corroborated")
    if corr is not None:
        out["corroborated"] = bool(corr)
    if "turn_dir" in s:                                             
        td = s.get("turn_dir")                           
                                                                     
                                                                      
        out["turn_dir"] = pathlib.Path(str(td)).name if td else None
    p = s.get("pack") or pack
    if p:
        out["pack"] = pathlib.Path(str(p)).name
    return out


def record(task: str, app: str, steps: list, outcome: str,
           ref: str = "", surface: str = "", pack=None) -> None:
    rec = {"ts": datetime.now(timezone.utc).isoformat(),
           "task": task, "app": app, "surface": surface,
           "steps": [_step_out(s, pack=pack) for s in steps],
           "outcome": outcome[:200], "ref": ref}
    if pack:
        rec["pack"] = pathlib.Path(str(pack)).name                   
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = FILE.stat().st_size
        except OSError:
            size = 0
        if size > MAX_BYTES:
            FILE.replace(_rotated(FILE))
        with FILE.open("a") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def _read_all(path=None) -> list:
    from . import learn
    return learn._read_jsonl(path or FILE)


_VERIFY_TAIL = " \u2014 verify"


def _rotated(path: pathlib.Path) -> pathlib.Path:
    return path.with_suffix(".jsonl.1")


def read_with_rotated(path=None) -> list:
    path = pathlib.Path(path) if path else FILE
    return _read_all(_rotated(path)) + _read_all(path)


def steps_for(turn: str, path=None, recs: list | None = None) -> list:
    if recs is None:
        recs = read_with_rotated(path)
    hit = next((r for r in reversed(recs)
                if turn and r.get("pack") == turn), None)
    return [{"tool": str(s.get("tool") or ""), "arg": str(s.get("arg") or ""),
             "result": str(s.get("result") or "").split(_VERIFY_TAIL)[0]}
            for s in (hit or {}).get("steps") or [] if isinstance(s, dict)]


def _labels() -> dict:
    from . import learn
    out = {}
    labs = [l for l in learn._read_jsonl(learn.LABELS_FILE)
            if l.get("ref")]
    if not labs:
        return out
                                               
    from . import config as _c
    transcripts = {}
    try:
        for line in _c.DECISIONS.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            if d.get("ts") and d.get("transcript"):
                transcripts[d["ts"]] = d["transcript"]
    except (OSError, ValueError):
        pass
    for lab in labs:
        ref = lab["ref"]
        out[ref] = lab.get("label", "")
        if ref in transcripts:
            out["task:" + transcripts[ref]] = lab.get("label", "")
    return out


def similar(task: str, app: str = "", k: int = 3,
            labels: dict | None = None, records: list | None = None) -> list:
    recs = _read_all() if records is None else records
    labs = _labels() if labels is None else labels
    toks = _tokens(task)
    if not toks:
        return []
    scored = []
    for r in recs:
        overlap = len(toks & _tokens(r.get("task", "")))
        score = overlap + (1 if app and r.get("app") == app else 0)
        if score <= 0:
            continue
        r = dict(r)
        out = r.get("outcome", "")
        r["outcome_failed"] = out.startswith(("ABORTED", "SKIP", "ERROR",
                                              "STALLED"))
                                                                       
                                                                       
        tb, _w = _terminal(r)
        r["verified_miss"] = tb == "missed"
        r["suspect_miss"] = tb == "missed_solo"
        r["failed"] = r["outcome_failed"] or r["verified_miss"]
        r["unproven"] = out.startswith("UNPROVEN")
        lab = (labs.get(r.get("ts")) or labs.get(r.get("ref") or "")
               or labs.get("task:" + r.get("task", ""), ""))
        r["corrected"] = lab == "incorrect"
        scored.append((score, r))
    scored.sort(key=lambda s: -s[0])
    return [r for _, r in scored[:k]]


def _terminal(rec: dict) -> tuple:
    from . import learn
    return learn.terminal_evidence(rec.get("steps") or [])


def _fmt_steps(steps: list, limit: int = 8) -> str:
    return " → ".join(f"{s.get('tool')} {s.get('arg', '')[:24]}".rstrip()
                      for s in steps[:limit])


def context_for(task: str, app: str = "", cfg: dict | None = None,
                records: list | None = None,
                labels: dict | None = None) -> str:
    if (cfg or {}).get("traj", {}).get("enabled", "true") != "true":
        return ""
    k = int((cfg or {}).get("traj", {}).get("max_inject", "3"))
    priors = similar(task, app, k=k, records=records, labels=labels)
    if not priors:
        return ""
    lines = ["Prior attempts at this or similar tasks:"]
    for r in priors:
        steps = _fmt_steps(r.get("steps", []))
        if r["failed"] or r["corrected"]:
            why = r['outcome'][:60]
            if r.get("verified_miss") and not r.get("outcome_failed"):
                why = f"reported {why} but last action verified missed"
            lines.append(
                f"- FAILED run ({why}): {steps or 'no steps'}"
                " — do not repeat this branch")
        elif r.get("unproven"):
            lines.append(
                f"- unconfirmed run (never checked): {steps or 'no steps'}")
        elif r.get("suspect_miss"):
            lines.append(
                f"- prior success: {steps or 'no steps'} — caution:"
                " final action missed (single-source, unverified)")
        else:
            lines.append(f"- prior success: {steps or 'no steps'}")
                                                                                                                    
                                                          
    body, _ = framing.clean("\n".join(lines), framing.CAP_CHARS)
    return framing.data_block(
        "prior attempts", "What earlier runs did on similar tasks.",
        body, source="earlier runs Wisp recorded")
