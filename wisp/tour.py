import dataclasses
import json
import time

from . import config, trace


@dataclasses.dataclass(frozen=True)
class TourStep:
    id: str
    say: str
    needs: str = ""                                                


STEPS = (
    TourStep("hello", "Hi, I'm Wisp. Hold your talk key, speak, and let go; "
                      "I'll answer out loud. Let's try a few things."),
    TourStep("draw", "Hold the key and say: show me where the clock is. "
                     "I'll draw on your screen.", "draw"),
    TourStep("circle", "Now say: circle the biggest window. I'll draw a "
                       "ring around it.", "ring"),
    TourStep("ask", "Now ask about your screen. Say: what am I looking at?",
             "answer"),
    TourStep("dictation", "Last one. Say: type hello world, and I'll type "
                          "it where your cursor is.", "dictation"),
)
_BY_ID = {s.id: s for s in STEPS}


def _route(rec: dict) -> str:
    a = rec.get("answers") if isinstance(rec.get("answers"), dict) else {}
    r = a.get("route") if isinstance(a.get("route"), dict) else {}
    return str(r.get("choice") or "")


def turns_since(since_iso: str, decisions=None, trace_file=None) -> list:
    path = decisions or config.DECISIONS
    out = []
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or str(rec.get("ts") or "") <= since_iso:
            continue
        pts, drws = [], []
        for ev in trace.read(trace_file, tail=10000, turn=rec.get("turn", ""),
                             kind="act"):
            if ev.get("step") == "points":
                d = ev.get("data") or ev.get("detail") or {}
                pts += d.get("points") or []
                drws += d.get("drawings") or []
        out.append({"turn": rec.get("turn", ""), "route": _route(rec),
                    "points": pts, "drawings": drws})
    return out


def passed(step: TourStep, turns: list) -> bool:
    for t in turns:
        if step.needs == "draw" and (t["drawings"] or t["points"]):
            return True
        if step.needs == "ring" and any(
                isinstance(d, dict) and d.get("kind") == "ring"
                for d in t["drawings"]):
            return True
        if step.needs == "answer" and t["route"] == "answer":
            return True
        if step.needs == "dictation" and t["route"] == "dictation":
            return True
    return False


def run(say, turns, mark, log=print, only="", wait_s: float = 90.0,
        poll_s: float = 1.0, sleep=time.sleep, clock=time.monotonic,
        done=()) -> list:
    results = []
    for step in STEPS:
        if only and step.id != only:
            continue
        if step.id in done and not only:
            results.append({"id": step.id, "status": "already"})
            continue
        since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        say(step.say)
        ok = not step.needs
        end = clock() + wait_s
        while not ok and clock() < end:
            sleep(poll_s)
            ok = passed(step, turns(since))
        if ok:
            mark(step.id)
        log(f"tour {step.id}: {'pass' if ok else 'skipped'}")
        results.append({"id": step.id,
                        "status": "passed" if ok else "skipped"})
    return results
