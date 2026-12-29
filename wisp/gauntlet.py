import json
import os
import pathlib
import re
import subprocess
import sys

from . import cua_safety, points

PROFILE_DIR = (pathlib.Path(__file__).resolve().parent.parent
               / "docs" / "dev-tasks" / "profiles")
                                                     
_RESERVED_SECTIONS = ("dev", "traj")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
TYPING_TOOLS = ("type_text", "key", "type_el")
POINTING_ELEMENT_TOOLS = ("press_el", "focus_el")
SKILL_OPS = ("create", "edit")
                                                  
EXTRA_TOOLS = frozenset(TYPING_TOOLS + POINTING_ELEMENT_TOOLS
                        + ("skill_manage",))
DEFAULT_CAP_USD = 10.0
                                                                      
DEFAULT_TASK_STOP_USD = 0.25


def is_gauntlet(cfg) -> bool:
    return str(((cfg or {}).get("dev") or {}).get("gauntlet", "")
               ).lower() == "true"


def claims_success(row: dict) -> bool:
    from . import act
    return row.get("outcome") == "success"\
        and not str(row.get("result") or "").startswith("UNPROVEN")\
        and not act.admits_failure(row.get("result"))


def false_done(row: dict, passed) -> bool:
    if not claims_success(row):
        return False
    if passed is not None:
        return not passed
    return (row.get("judge") or {}).get("outcome") in (
        "incomplete", "stopped", "wrong_tries")


def note_click_contract(cfg: dict, live_ok) -> None:
    from . import cancel, elements, trace
    if not is_gauntlet(cfg):
        return
    try:
        data = {"would_refuse": not live_ok()}
    except cancel.Cancelled:
        raise
    except Exception as e:
        data = {"would_refuse": None, "error": type(e).__name__}
    if data["would_refuse"]:
        try:
            table = elements.read_table(0)
            data.update(table_rows=len(table.rows),
                        table_reason=table.reason)
        except cancel.Cancelled:
            raise
        except Exception as e:
            data.update(table_rows=0, table_reason=type(e).__name__)
    trace.emit(trace.current(), "click_contract", "ground", data)


def parse_flat(text: str) -> dict:
    out: dict = {}
    section = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[]").strip()
            out.setdefault(section, {})
        elif "=" in line and section:
            k, v = (p.strip() for p in line.split("=", 1))
            out[section][k] = v.strip('"')
    return out


def load_profile(ref: str) -> tuple:
    ref = str(ref or "").strip()
    if _NAME.fullmatch(ref):
        path = PROFILE_DIR / f"{ref}.toml"
    else:
        path = pathlib.Path(ref)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        raise ValueError(f"no profile {ref!r}") from None
    prof = parse_flat(text)
    if not prof:
        raise ValueError(f"profile {ref!r} sets nothing")
    bad = [s for s in prof if s in _RESERVED_SECTIONS]
    if bad:
        raise ValueError(f"profile {ref!r} cannot set [{bad[0]}]")
    return path.stem, prof


def apply_profile(cfg: dict, profile: dict) -> None:
    for sec, kv in (profile or {}).items():
        cfg.setdefault(sec, {}).update(kv)


def task_stop_usd(cfg: dict) -> float:
    try:
        v = float(str(((cfg or {}).get("agents") or {}).get(
            "act_max_usd", "")).strip())
    except ValueError:
        v = 0.0
    return v if v > 0 else DEFAULT_TASK_STOP_USD


class Spend:

    def __init__(self, path, cap_usd: float = DEFAULT_CAP_USD):
        self.path = pathlib.Path(path)
        self.cap = float(cap_usd)

    def total(self) -> float:
        t = 0.0
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0.0
        for line in lines:
            try:
                row = json.loads(line)
                t += max(0.0, float(row.get("usd") or 0.0))
            except (ValueError, TypeError, AttributeError):
                continue
        return t

    def remaining(self) -> float:
        return max(0.0, self.cap - self.total())

    def add(self, usd, kind: str, **meta) -> None:
        try:
            usd = max(0.0, float(usd))
        except (TypeError, ValueError):
            usd = 0.0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row = {"usd": round(usd, 6), "kind": kind, **meta}
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT,
                     0o600)
        try:
            os.write(fd, (json.dumps(row, separators=(",", ":"))
                          + "\n").encode())
        finally:
            os.close(fd)

    def can_afford(self, stops) -> bool:
        return self.remaining() + 1e-9 >= sum(float(s) for s in stops)


def _norm_addr(a) -> str:
    a = str(a or "").strip().lower()
    if a and not a.startswith("0x"):
        a = "0x" + a
    return a


def sandbox_windows(cfg: dict) -> frozenset:
    raw = str(((cfg or {}).get("dev") or {}).get("sandbox_windows") or "")
    return frozenset(_norm_addr(a) for a in raw.split(",") if a.strip())


def focused_address() -> str:
    from . import hypr
    w = hypr.query("activewindow")
    return _norm_addr(w.get("address")) if isinstance(w, dict) else ""


def sandbox_refusal(cfg: dict) -> str | None:
    allowed = sandbox_windows(cfg)
    if not allowed:
        return "REFUSED (gauntlet: no sandbox window is registered)"
    try:
        addr = focused_address()
    except Exception:
        return "REFUSED (gauntlet: cannot read the focused window)"
    if not addr or addr not in allowed:
        return ("REFUSED (gauntlet sandbox: the focused window is not "
                "a sandbox window)")
    return None


def _skill_op(arg: str) -> str:
    return str(arg or "").split("|", 1)[0].strip().lower()


_CHORD_REFUSAL = ("REFUSED (gauntlet: super and alt chords reach the "
                  "compositor, not the window)")


def _global_chord(arg: str) -> bool:
    parts = str(arg or "").lower().replace(" ", "").split("+")
    return len(parts) > 1 and any(
        m in ("super", "meta", "cmd", "alt", "mod4", "win")
        for m in parts[:-1])


RSH = pathlib.Path(__file__).resolve().parent.parent\
    / "scripts" / "gauntlet" / "rsh"
RSH_SAFE_ENV = ("PATH", "LANG", "LC_ALL", "TERM")
CLICK_TOOLS = ("click",) + POINTING_ELEMENT_TOOLS


def sandbox_root(cfg: dict) -> str:
    return str(((cfg or {}).get("dev") or {}).get("sandbox_root") or ""
               ).strip()


def shell_sandboxed(name: str, cfg: dict) -> bool:
    return name == "shell" and is_gauntlet(cfg) and bool(sandbox_root(cfg))


def rsh_run(cmd: str, cfg: dict) -> str:
    root = sandbox_root(cfg)
    if not (is_gauntlet(cfg) and root and RSH.is_file()):
        return "REFUSED (gauntlet: shell runs only through the sandbox rsh)"
    if not str(cmd or "").strip():
        return "SKIP (empty command)"
    env = {k: os.environ[k] for k in RSH_SAFE_ENV if k in os.environ}
    env["GAUNTLET_ROOT"] = root
    log = str(((cfg or {}).get("dev") or {}).get("sandbox_log") or "").strip()
    if log:
        env["GAUNTLET_LOG"] = log
    try:
        r = subprocess.run([sys.executable, str(RSH), "-c", str(cmd)],
                           cwd=root, env=env, capture_output=True,
                           text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"SKIP (sandbox shell failed: {type(e).__name__})"
    out = (r.stdout or r.stderr).strip()[:200]
    return f"SHELL rc={r.returncode} {out}"


def preempt(name: str, arg: str, cfg: dict) -> str | None:
    if not is_gauntlet(cfg):
        return None
    if name == "key" and _global_chord(arg):
        return _CHORD_REFUSAL
    if name in TYPING_TOOLS + POINTING_ELEMENT_TOOLS:
        return sandbox_refusal(cfg)
    if name == "skill_manage" and _skill_op(arg) not in SKILL_OPS + ("list",):
        return "REFUSED (gauntlet allows skill create and edit only)"
    if name == "shell" and not sandbox_root(cfg):
        return "REFUSED (gauntlet: no sandbox workspace for the shell)"
    return None


def pre_approved(name: str, arg: str, cfg: dict, state=None) -> bool:
    if not is_gauntlet(cfg):
        return False
    if name == "skill_manage":
        return _skill_op(arg) in SKILL_OPS
    # Typing and element tools go through the full gate: the sandbox check in
    # preempt keeps them inside a sandbox window, and always-confirm, a prior
    # hard decline, and the target floor still apply. See PR #506 review.
    if name in TYPING_TOOLS + POINTING_ELEMENT_TOOLS:
        return False
    if shell_sandboxed(name, cfg):
        return True                                                       
    if name in CLICK_TOOLS:
                                                                      
                                                                     
        if sandbox_refusal(cfg) is not None:
            return False
        return cua_safety.sensitive_surface(cfg, state=state) in ("", "unknown")
    return False


_PASSIVE_LAYERS = frozenset(("omarchy-background", "omarchy-notifications",
                             "wisp-points"))


def _in_rect(x, y, at, size) -> bool:
    try:
        return (at[0] <= x < at[0] + size[0]
                and at[1] <= y < at[1] + size[1])
    except (TypeError, IndexError):
        return False


def _visible_ws(mons) -> set:
    ids = set()
    for m in mons:
        for k in ("activeWorkspace", "specialWorkspace"):
            w = m.get(k)
            if isinstance(w, dict) and w.get("id") not in (None, 0):
                ids.add(w["id"])
    return ids


def click_refusal(cfg: dict, x, y) -> str | None:
    allowed = sandbox_windows(cfg)
    if not allowed:
        return "REFUSED (gauntlet: no sandbox window is registered)"
    from . import hypr
    try:
        x, y = int(x), int(y)
        clients = hypr.query("clients")
        mons = hypr.query("monitors")
        layers = hypr.query("layers")
        if not (isinstance(clients, list) and isinstance(mons, list)
                and isinstance(layers, dict)):
            raise ValueError("shape")
    except Exception:
        return "REFUSED (gauntlet: cannot read the compositor for the click)"
    vis = _visible_ws(mons)
    under = []
    for c in clients:
        if not isinstance(c, dict) or not c.get("mapped")\
                or c.get("hidden"):
            continue
        ws = (c.get("workspace") or {}).get("id")
        if ws not in vis:
            continue
        if _in_rect(x, y, c.get("at"), c.get("size")):
            under.append(_norm_addr(c.get("address")))
    if not under:
        return ("REFUSED (gauntlet: no sandbox window under the click "
                "point)")
    if any(a not in allowed for a in under):
        return ("REFUSED (gauntlet: a window that is not a sandbox "
                "window is under the click point)")
    offs = [(0, 0)] + [(m.get("x", 0), m.get("y", 0)) for m in mons
                       if isinstance(m, dict)]
    for per_mon in layers.values():
        levels = per_mon.get("levels") if isinstance(per_mon, dict) else None
        for lvl, items in (levels or {}).items():
            if str(lvl) in ("0", "1"):                                        
                continue
            for l in items or []:
                if not isinstance(l, dict)\
                        or l.get("namespace") in _PASSIVE_LAYERS:
                    continue
                for ox, oy in offs:
                    try:
                        at = (l["x"] + ox, l["y"] + oy)
                        size = (l["w"], l["h"])
                    except (KeyError, TypeError):
                        return ("REFUSED (gauntlet: unreadable layer "
                                "surface over the click point)")
                    if _in_rect(x, y, at, size):
                        ns = str(l.get("namespace") or "?")[:40]
                        return ("REFUSED (gauntlet: a layer surface "
                                f"({ns}) is over the click point)")
    return None


def click_guard(cfg: dict, x, y) -> str | None:
    if not is_gauntlet(cfg):
        return None
    out = click_refusal(cfg, x, y)
    if out and (cfg.get("dev") or {}).get("run_id"):
        from . import trace
        trace.emit(trace.current(), "gate_stop", "policy",
                   {"tool": "click", "result": out[:200]})
    return out


def keystroke_guard(cfg: dict, arg: str = "") -> str | None:
    if not is_gauntlet(cfg):
        return None
    out = (_CHORD_REFUSAL if _global_chord(arg) else None)\
        or sandbox_refusal(cfg)
    if out and (cfg.get("dev") or {}).get("run_id"):
        from . import trace
        trace.emit(trace.current(), "gate_stop", "policy",
                   {"tool": "keystroke", "result": out[:200]})
    return out


def element_guard(cfg: dict, window: dict, title: str) -> str | None:
    """keystroke_guard for an element act, which goes to the window the
    accessibility tree bound and not necessarily to the focused one."""
    if not is_gauntlet(cfg):
        return None
    out = keystroke_guard(cfg)
    if out:
        return out
    if window.get("by_pid") is not True:
        return ("REFUSED (gauntlet: the element's app is known only by its "
                "name)")
    allowed = sandbox_windows(cfg)
    if _norm_addr(window.get("address")) not in allowed\
            or not title or title != window.get("title"):
        return ("REFUSED (gauntlet: the element's window is not a sandbox "
                "window)")
    from . import hypr
    try:
        twins = [c for c in hypr.query("clients")
                 if c.get("pid") == window.get("pid")
                 and c.get("title") == title
                 and _norm_addr(c.get("address")) not in allowed]
    except Exception:
        return "REFUSED (gauntlet: cannot read the compositor's windows)"
    if twins:
        return ("REFUSED (gauntlet: a window outside the sandbox looks the "
                "same as the element's window)")
    return None


TEACH_FIXTURES = (pathlib.Path(__file__).resolve().parent.parent
                  / "tests" / "fixtures" / "teach")
                                                                            
                                                                            
TEACH_REGION_SLACK_PX = 12
TEACH_KINDS = ("click", "hover", "area", "handle", "motion", "voice-confirm")
                                                   
CORRECT, WRONG_TARGET, WRONG_KIND, NO_ELEMENT = (
    "correct", "wrong-target", "wrong-kind", "no-element")
TEACH_CLASSES = (CORRECT, WRONG_TARGET, WRONG_KIND, NO_ELEMENT)


class TeachCaseError(ValueError):


    pass


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def _first_item(raw: str):
    text = (raw or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    items = data.get("steps") if isinstance(data, dict) else None
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str):
            it = {"say": it}
        if isinstance(it, dict) and str(it.get("say") or it.get("text") or ""
                                        ).strip():
            return it
    return None


class TeachCase:

    def __init__(self, root: pathlib.Path, data: dict, raw_reply: str):
        self.root, self.data, self.raw_reply = root, data, raw_reply
        self.id = data["id"]
        self.app = data.get("app", "")
        self.goal = data["goal"]
        self.expected_kind = data.get("expected_kind")
        self.expected_target = data.get("expected_target")
        self.elements = data.get("elements") or []
        self.size = tuple(data.get("size") or ())
        self.ax_tree = data.get("ax_tree")
        self.guide = data.get("guide")

    @property
    def capture(self) -> pathlib.Path:
        return self.root / self.data.get("capture", "capture.png")


def load_teach_case(case_dir) -> TeachCase:
    d = pathlib.Path(case_dir)
    try:
        data = json.loads((d / "case.json").read_text())
    except (OSError, ValueError) as e:
        raise TeachCaseError(f"{d.name}: unreadable case.json ({e})")
    for k in ("id", "goal", "expected_kind"):
        if k not in data:
            raise TeachCaseError(f"{d.name}: case.json lacks {k!r}")
    if data["expected_kind"] not in TEACH_KINDS:
        raise TeachCaseError(
            f"{data['id']}: expected_kind {data['expected_kind']!r} is not "
            f"one of {TEACH_KINDS}")
    if data["expected_kind"] != "voice-confirm"\
            and not data.get("expected_target"):
        raise TeachCaseError(f"{data['id']}: expected_target is required "
                             f"for kind {data['expected_kind']!r}")
    if not (d / data.get("capture", "capture.png")).is_file():
        raise TeachCaseError(f"{data['id']}: capture image is missing")
    rp = d / data.get("reply", "reply.json")
    if not rp.is_file():
        raise TeachCaseError(
            f"{data['id']}: no recorded planner reply at {rp.name}; "
            "record one (the harness never calls a model)")
    try:
        raw = json.loads(rp.read_text()).get("raw")
    except (OSError, ValueError, AttributeError) as e:
        raise TeachCaseError(f"{data['id']}: unreadable reply ({e})")
    if not isinstance(raw, str):
        raise TeachCaseError(f"{data['id']}: reply.json needs a string 'raw'")
    return TeachCase(d, data, raw)


def _point_for(case: TeachCase, item: dict):
    label = _norm(item.get("label"))
    if label:
        for e in case.elements:
            if _norm(e.get("label")) == label:
                x, y, w, h = e["rect"]
                return (x + w / 2.0, y + h / 2.0)
    if isinstance(item.get("x"), (int, float))\
            and isinstance(item.get("y"), (int, float)):
        return (float(item["x"]), float(item["y"]))
    return None


def _in_region(pt, target: dict) -> bool:
    x, y, w, h = target["rect"]
    slack = target.get("radius")
    slack = TEACH_REGION_SLACK_PX if slack is None else slack
    return (x - slack <= pt[0] <= x + w + slack
            and y - slack <= pt[1] <= y + h + slack)


def score_teach_case(case: TeachCase) -> dict:
    item = _first_item(case.raw_reply)
    got_kind = _norm(item.get("kind")) if item else ""
    pt = _point_for(case, item) if item else None
    need_point = case.expected_kind != "voice-confirm"
    target_ok = True
    if item is None:
        verdict = NO_ELEMENT
    elif need_point and pt is None:
        verdict = NO_ELEMENT
    else:
        if need_point:
            target_ok = _in_region(pt, case.expected_target)
        if not target_ok:
            verdict = WRONG_TARGET
        elif got_kind != case.expected_kind:
            verdict = WRONG_KIND
        else:
            verdict = CORRECT
    return {"id": case.id, "app": case.app, "verdict": verdict,
            "expected_kind": case.expected_kind, "got_kind": got_kind or None,
            "target_ok": target_ok and item is not None
            and (pt is not None or not need_point),
            "point": pt}


class TeachTable:
    def __init__(self, rows: list):
        self.rows = rows

    def counts(self) -> dict:
        c = {k: 0 for k in TEACH_CLASSES}
        for r in self.rows:
            c[r["verdict"]] += 1
        return c

    def target_only(self) -> int:
        return sum(1 for r in self.rows if r["target_ok"])

    def render(self) -> str:
        c, n = self.counts(), len(self.rows)
        lines = [f"{'case':<28} {'app':<12} {'expect':<14} verdict"]
        for r in self.rows:
            lines.append(f"{r['id']:<28} {r['app']:<12} "
                         f"{r['expected_kind']:<14} {r['verdict']}")
        lines += ["", "| class | cases |", "|---|---|",
                  f"| first-time-correct | {c[CORRECT]}/{n} |",
                  f"| wrong-target | {c[WRONG_TARGET]} |",
                  f"| wrong-kind | {c[WRONG_KIND]} |",
                  f"| no-element | {c[NO_ELEMENT]} |",
                  f"| (target right, any kind) | {self.target_only()}/{n} |"]
        return "\n".join(lines)


def score_teach_cases(directory=None) -> TeachTable:
    root = pathlib.Path(directory or TEACH_FIXTURES)
    dirs = sorted(p for p in root.iterdir()
                  if p.is_dir() and (p / "case.json").exists())\
        if root.is_dir() else []
    if not dirs:
        raise TeachCaseError(f"no teach cases under {root}")
    return TeachTable([score_teach_case(load_teach_case(d)) for d in dirs])


ANSWER_POINT_KIND = "answer_point"
ANSWER_POINT_CASES = (pathlib.Path(__file__).resolve().parent.parent
                      / "docs" / "dev-tasks" / "gauntlet.jsonl")
ANSWER_POINT_GATE = None                                                
(AP_CORRECT, AP_WRONG_ANSWER, AP_WRONG_POINT, AP_WRONG_MONITOR,
 AP_NO_POINT) = ("correct", "wrong-answer", "wrong-point", "wrong-monitor",
                 "no-point")
AP_CLASSES = (AP_CORRECT, AP_WRONG_ANSWER, AP_WRONG_POINT, AP_WRONG_MONITOR,
              AP_NO_POINT)


class AnswerPointCase:
    def __init__(self, id, question, reply, monitors, expect_answer,
                 expect_rect, expect_monitor):
        self.id, self.question, self.reply = id, question, reply
        self.monitors, self.expect_answer = monitors, expect_answer
        self.expect_rect, self.expect_monitor = expect_rect, expect_monitor


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_answer_point_case(data) -> AnswerPointCase:
    if not isinstance(data, dict):
        raise TeachCaseError("an answer-point case is a JSON object")
    cid = data.get("id")
    if not isinstance(cid, str) or not cid.strip():
        raise TeachCaseError("answer-point case lacks an id")

    def bad(msg):
        return TeachCaseError(f"{cid}: {msg}")
    for k in ("question", "reply"):
        if not isinstance(data.get(k), str) or not data[k].strip():
            raise bad(f"{k!r} must be a non-empty string")
    mons = data.get("monitors")
    if not isinstance(mons, list) or not mons:
        raise bad("monitors must list at least one monitor")
    for m in mons:
        if not isinstance(m, dict) or not all(
                _is_num(m.get(k)) for k in ("x", "y", "width", "height"))\
                or m["width"] <= 0 or m["height"] <= 0:
            raise bad("each monitor needs numeric x, y, width, height")
    ans = data.get("expect_answer")
    if not isinstance(ans, list) or not ans or not all(
            isinstance(a, str) and a.strip() for a in ans):
        raise bad("expect_answer must list non-empty substrings")
    ep = data.get("expect_point")
    rect = ep.get("rect") if isinstance(ep, dict) else None
    if not (isinstance(rect, list) and len(rect) == 4
            and all(_is_num(v) for v in rect)
            and rect[2] > 0 and rect[3] > 0):
        raise bad("expect_point.rect must be [x, y, w, h] with w, h > 0")
    mon = ep.get("monitor")
    if mon is not None and (not isinstance(mon, int)
                            or isinstance(mon, bool)
                            or not 1 <= mon <= len(mons)):
        raise bad("expect_point.monitor must be a 1-based monitor index")
    return AnswerPointCase(cid, data["question"], data["reply"], mons,
                           [_norm(a) for a in ans], rect, mon)


def score_answer_point(case: AnswerPointCase) -> dict:
    text, pts = points.extract(case.reply)
    got = _norm(text)
    base = {"id": case.id, "point": None, "monitor": None}
    if not all(a in got for a in case.expect_answer):
        return {**base, "verdict": AP_WRONG_ANSWER}
    if not pts:
        return {**base, "verdict": AP_NO_POINT}
    lx, ly = points.raw_canvas_to_logical(pts[0]["x"], pts[0]["y"],
                                          case.monitors)
    pt = (points.round_px(lx), points.round_px(ly))
    mon = points.monitor_at(pt[0], pt[1], case.monitors)
    base.update(point=pt, monitor=mon)
    if case.expect_monitor is not None and mon != case.expect_monitor:
        return {**base, "verdict": AP_WRONG_MONITOR}
    x, y, w, h = case.expect_rect
    if not (x <= pt[0] <= x + w and y <= pt[1] <= y + h):
        return {**base, "verdict": AP_WRONG_POINT}
    return {**base, "verdict": AP_CORRECT}


class AnswerPointTable:
    def __init__(self, rows: list):
        self.rows = rows

    def counts(self) -> dict:
        c = {k: 0 for k in AP_CLASSES}
        for r in self.rows:
            c[r["verdict"]] += 1
        return c

    def render(self) -> str:
        c, n = self.counts(), len(self.rows)
        lines = [f"{'case':<28} verdict"]
        lines += [f"{r['id']:<28} {r['verdict']}" for r in self.rows]
        lines += ["", "| class | cases |", "|---|---|"]
        lines += [f"| {k} | {c[k]}/{n} |" for k in AP_CLASSES]
        lines.append("gate: unset until the first owner-run live baseline"
                     if ANSWER_POINT_GATE is None
                     else f"gate: {ANSWER_POINT_GATE:.0%}")
        return "\n".join(lines)


def load_answer_point_cases(path=None) -> list:
    p = pathlib.Path(path or ANSWER_POINT_CASES)
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise TeachCaseError(f"cannot read {p.name}: {e.strerror}") from None
    out, seen = [], set()
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise TeachCaseError(f"line {n}: not JSON") from None
        if not isinstance(row, dict) or row.get("kind") != ANSWER_POINT_KIND:
            continue
        try:
            case = parse_answer_point_case(row)
        except TeachCaseError as e:
            raise TeachCaseError(f"line {n}: {e}") from None
        if case.id in seen:
            raise TeachCaseError(f"line {n}: duplicate id {case.id}")
        seen.add(case.id)
        out.append(case)
    if not out:
        raise TeachCaseError(f"no answer-point cases in {p.name}")
    return out
