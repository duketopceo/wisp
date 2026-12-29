#!/usr/bin/env python3
import argparse
import contextlib
import hashlib
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
import importlib.util
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from wisp import gauntlet as gmode              

_spec = importlib.util.spec_from_file_location(
    "gauntlet_sandbox", HERE / "gauntlet" / "sandbox.py")
sandbox = importlib.util.module_from_spec(_spec)
sys.modules["gauntlet_sandbox"] = sandbox
_spec.loader.exec_module(sandbox)

_spec = importlib.util.spec_from_file_location(
    "isolated_session_mod", HERE / "isolated_session.py")
isolated = sys.modules.get("isolated_session_mod")\
    or importlib.util.module_from_spec(_spec)
if "isolated_session_mod" not in sys.modules:
    sys.modules["isolated_session_mod"] = isolated
    _spec.loader.exec_module(isolated)

DEFAULT_CASES = ROOT / "docs" / "dev-tasks" / "gauntlet.jsonl"
DEFAULT_DIR = pathlib.Path.home() / ".local" / "share" / "wisp-gauntlet"
SERVICE = "wispd.service"
EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2
CATEGORIES = ("browser", "files", "terminal", "windows", "menu")
APPS = sandbox.APPS + ("menu",)
CHECK_TYPES = ("judge", "title_regex", "file_exists", "url_host", "rsh_log",
               "window_workspace", "geometry_changed", "window_focused",
               "window_monitor")
SESSIONS = ("live", "isolated")
_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
TASK_CHARS = 300                                                       
                                                                   
_SLACK_S = 180
                                                              
JUDGE_RESERVE_USD = 0.02
_ATTEMPT_INDEX = {1: 0, "learn": 1, 2: 2}
SCORE_COLUMNS = ("arm", "engine", "tuning", "held-out", "false done tuning",
                 "false done held-out", "skill wins", "spend", "by provider")


class CaseError(ValueError):
    pass


def case_digest(case: dict) -> str:
    data = json.dumps(case, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def validate_case(c) -> list:
    if not isinstance(c, dict):
        return ["a case is a JSON object"]
    errs = []
    if not isinstance(c.get("id"), str) or not _ID.fullmatch(c["id"]):
        errs.append("id must be a lowercase slug")
    if c.get("category") not in CATEGORIES:
        errs.append(f"category must be one of {CATEGORIES}")
    if c.get("app") not in APPS:
        errs.append(f"app must be one of {APPS}")
    goal = c.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        errs.append("goal is required")
    elif len(" ".join(goal.split())) > TASK_CHARS:
        errs.append(f"goal is over {TASK_CHARS} chars")
    for k in ("learnable", "held_out"):
        if not isinstance(c.get(k), bool):
            errs.append(f"{k} must be true or false")
    if not isinstance(c.get("minimal_steps"), int)\
            or isinstance(c.get("minimal_steps"), bool)\
            or c["minimal_steps"] < 1:
        errs.append("minimal_steps must be a whole number of at least 1")
    chk = c.get("check")
    if not isinstance(chk, dict) or chk.get("type") not in CHECK_TYPES:
        errs.append(f"check.type must be one of {CHECK_TYPES}")
    elif chk.get("type") == "geometry_changed" and "direction" in chk:
        if (chk.get("what") != "size"
                or chk["direction"] not in ("wider", "narrower")):
            errs.append("geometry_changed direction needs what=size and "
                        "wider or narrower")
    for k in ("setup",):
        if k in c and not isinstance(c[k], dict):
            errs.append(f"{k} must be an object")
    also = c.get("also", [])
    if not isinstance(also, list) or any(a not in sandbox.APPS
                                         for a in also):
        errs.append("also must list sandbox apps")
    sessions = c.get("sessions", list(SESSIONS))
    if not isinstance(sessions, list) or not sessions\
            or any(x not in SESSIONS for x in sessions):
        errs.append(f"sessions must list some of {SESSIONS}")
    if "skip" in c and (not isinstance(c["skip"], str)
                        or not c["skip"].strip()):
        errs.append("skip must be a reason")
    if c.get("learnable") is True and (
            c.get("app") not in sandbox.APPS or not c.get("skill_seed")):
        errs.append("a learnable case needs a sandbox app and a skill_seed")
    return errs


def load_cases(path) -> list:
    out, seen = [], set()
    try:
        lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise CaseError(f"cannot read {path}: {e.strerror}") from None
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            c = json.loads(line)
        except ValueError:
            raise CaseError(f"line {n}: not JSON") from None
        if isinstance(c, dict) and c.get("kind") == "answer_point":
            continue                                               
        errs = validate_case(c)
        if not errs and c["id"] in seen:
            errs = [f"duplicate id {c['id']}"]
        if errs:
            raise CaseError(f"line {n}: " + "; ".join(errs))
        seen.add(c["id"])
        out.append(c)
    if not out:
        raise CaseError("no cases")
    return out


def skip_reason(case, session) -> str | None:
    if case.get("skip"):
        return case["skip"]
    if session not in case.get("sessions", SESSIONS):
        return f"not run in the {session} session"
    return None


def case_apps(case) -> list:
    if case["app"] not in sandbox.APPS:
        return []
    return [case["app"]] + [a for a in case.get("also", [])
                            if a != case["app"]]


def learn_goal(case, win_class="") -> str:
    goal = " ".join(case["goal"].split())
    goal = goal[0].lower() + goal[1:] if goal else goal
    tail = (f" - save an app skill with app_classes: {win_class}"
            if win_class else " - save an app skill")
    if (case.get("check") or {}).get("type") == "url_host":
        tail += f", url_hosts: {case['check']['host']}"
    return ("learn how to " + goal)[:TASK_CHARS - len(tail)] + tail


def skill_outcome(case, r1, r2, reused: bool) -> dict:
    if not case.get("learnable") or r2 is None:
        return {"eligible": False, "win": False, "reason": "not learnable"
                if not case.get("learnable") else "no run 2"}
    if r1["success"] and r1["steps"] <= case["minimal_steps"]:
        return {"eligible": False, "win": False, "reason": "no headroom"}
    better = (not r1["success"] and r2["success"]) or\
        (r1["success"] and r2["success"] and r2["steps"] < r1["steps"])
    win = bool(reused and better)
    return {"eligible": True, "win": win,
            "reason": "won" if win else
            ("skill not reused" if not reused else "no improvement")}


def failure_class(a) -> str:
    row = a.get("row")
    if row is None:
        return "not run (spend stop or driver error)"
    if row.get("outcome") == "stopped":
        for s in row.get("steps") or []:
            if s.get("stopped"):
                m = re.sub(r"[^a-z ]+", "", str(
                    s.get("result") or "").lower()).strip()
                return "stopped: " + " ".join(m.split()[:6])
        return "stopped: " + " ".join(str(row.get("result") or "")
                                      .lower().split()[:4])
    if row.get("outcome") == "success":
        return "acted, but the check failed"
    res = str(row.get("result") or "")
    if res.startswith("budget"):
        return "budget stop"
    return "incomplete: " + " ".join(re.sub(
        r"\d+", "N", res.lower()).split()[:4])


def _active_workspace():
    try:
        from wisp import hypr
        ws = hypr.query("activeworkspace")
        v = ws.get("id") if isinstance(ws, dict) else None
        return int(v) if v is not None else None
    except Exception:                                                 
        return None


def _restore_workspace(ws) -> None:
    if ws is None:
        return
    try:
        from wisp import hypr
        hypr.run_lua(hypr.focus_workspace(ws))
    except Exception:                                                 
        pass


class Deps:

    def __init__(self, env=None, clock=time.monotonic, sleep=time.sleep,
                 iso=None):
        self.env = dict(os.environ if env is None else env)
        self.clock, self.sleep = clock, sleep
        self.iso = iso                                                   

    def sock_file(self):
        if not self.iso:
            return None
        return pathlib.Path(self.iso["XDG_RUNTIME_DIR"]) / "wisp"\
            / "wispd.sock"

    def canary(self) -> tuple:
        return isolated.canary_for(self.iso)

    def systemctl(self, *argv) -> int:
        try:
            r = subprocess.run(["systemctl", "--user", *argv],
                               capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return 124
        return r.returncode

    def ollama_up(self) -> bool:
        import urllib.request
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:11434/api/tags", timeout=3) as r:
                return r.status == 200
        except OSError:
            return False

    def spawn_daemon(self, env, log_path):
        log = open(log_path, "ab")
        return subprocess.Popen(
            [sys.executable, str(ROOT / "wispd"), "daemon"], env=env,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True)

    def send(self, cmd: dict) -> dict:
        from wisp import ipc
        sf = self.sock_file()
        if sf is not None:
            return ipc.send(cmd, sock_file=sf, timeout=30)
        return ipc.send(cmd, timeout=30)

    def alive(self) -> bool:
        from wisp import ipc
        sf = self.sock_file()
        return ipc.alive(sf) if sf is not None else ipc.alive()

    def make_sandbox(self, root):
        if self.iso:
            return sandbox.Sandbox(
                root, base_env=session_env(self.env, self.iso),
                dbus=self.iso.get("DBUS_SESSION_BUS_ADDRESS") or None)
        return sandbox.Sandbox(root)

    def screenshot(self, path) -> bool:
        try:
            r = subprocess.run(["grim", str(path)], capture_output=True,
                               timeout=15,
                               env=(session_env(self.env, self.iso)
                                    if self.iso else None))
            return r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False


def seed_config() -> str:
    from wisp import config
    text = config.DEFAULT_CONFIG
    text = re.sub(r'(?m)^key_env = "keyring://wisp/openrouter,'
                  r'OPENROUTER_API_KEY"$',
                  'key_env = "OPENROUTER_API_KEY"', text)
                                                        
    return re.sub(r'(?m)^enabled = "auto"$', 'enabled = "false"', text)


def session_env(base: dict, iso=None) -> dict:
    env = dict(base)
    if iso:
        env.pop("DISPLAY", None)
        env.update(isolated.overrides(iso))
    return env


def daemon_env(base: dict, gdir, iso=None) -> dict:
                                                                     
                                                                 
    gdir = pathlib.Path(os.path.abspath(gdir))
    env = session_env(base, iso)
    home = gdir / "home"
    env.update({"HOME": str(home),
                "XDG_DATA_HOME": str(gdir / "data"),
                "XDG_CONFIG_HOME": str(gdir / "config"),
                "XDG_STATE_HOME": str(gdir / "state"),
                "XDG_CACHE_HOME": str(gdir / "cache")})
    return env


def _now_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _commit(root=ROOT) -> str:
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, timeout=10,
                              check=True).stdout.strip()
    try:
        head = git("rev-parse", "HEAD")
        return head + ("-dirty" if git("status", "--porcelain", "-uno")
                       else "")
    except (OSError, subprocess.SubprocessError):
        return ""


def aggregate_repeats(attempts, cases) -> list:
    import statistics
    order = {c["id"]: i for i, c in enumerate(cases)}
    groups: dict = {}
    for a in attempts:
        if a["n"] != 1 or a.get("capped") or a["case"] not in order:
            continue
        groups.setdefault((a["case"], a["arm"]), []).append(a)
    rows = []
    for (case, arm), xs in groups.items():
        wins = [1.0 if a["success"] else 0.0 for a in xs]
        steps = [float(a.get("steps") or 0) for a in xs]
        strict = sum(bool(a["success"]) and not (a.get("clicks") or {}).get(
            "would_refuse") for a in xs)
        rows.append({
            "case": case, "arm": arm, "runs": len(xs),
            "passed": int(sum(wins)), "rate": sum(wins) / len(xs),
            "strict_passed": strict, "strict_rate": strict / len(xs),
            "spread": statistics.pstdev(wins) if len(xs) > 1 else 0.0,
            "false_done": sum(bool(a.get("false_done")) for a in xs),
            "steps_mean": statistics.fmean(steps),
            "steps_sd": statistics.pstdev(steps) if len(xs) > 1 else 0.0,
            "held_out": bool(next(c for c in cases
                                  if c["id"] == case)["held_out"]),
        })
    return sorted(rows, key=lambda r: order[r["case"]])


class Gauntlet:
    def __init__(self, cases, profiles, gdir, cap, deps, out=print,
                 only=None, iso=None, repeats=1):
        self.cases = [c for c in cases if not only or c["id"] in only]
        self.profiles = profiles                                            
        self.gdir = pathlib.Path(os.path.abspath(gdir))
        self.data = self.gdir / "data" / "wisp"
        self.cap, self.deps, self.out = cap, deps, out
        self.run_id = "gauntlet-" + _now_id()
        self.rundir = self.gdir / "runs" / self.run_id
        self.spend = gmode.Spend(self.gdir / "spend.jsonl", cap)
        self.attempts: list = []
        self.stopped = ""
        self.seeded: set = set()
        self.box = None
        self.commit = _commit()
        self.terminal = None
        self.browser_proof = None
        self.iso = iso                                                    
        self.repeats = max(1, int(repeats))
        self._profile_refs: dict = {}

                                                                               
    def run(self) -> int:
        d = self.deps
        if self.iso:
                                                                     
                                                     
            ok, detail = d.canary()
            if not ok:
                self.out("isolated input canary failed; no case was "
                         f"run: {detail}")
                return EXIT_USAGE
        was_active = (not self.iso
                      and d.systemctl("is-active", SERVICE) == 0)
                                                                         
                                                                 
        started = was_active
        proc = None
        code = EXIT_OK
        prev_ws = _active_workspace()
        try:
            if was_active and d.systemctl("stop", SERVICE) != 0:
                self.out(f"could not stop {SERVICE}; nothing was started")
                return EXIT_FAIL
            if d.alive():
                self.out("a wisp daemon still answers; refusing to share "
                         "its socket")
                return EXIT_FAIL
            self._prepare_dirs()
            proc = d.spawn_daemon(daemon_env(d.env, self.gdir, self.iso),
                                  self.rundir / "daemon.log")
            self._wait_alive()
            self._snapshot_seed()
            d.send({"cmd": "dev", "op": "on"})
            self.box = d.make_sandbox(self.gdir / "sandbox")
            self.browser_proof = self.box.browser_proof_flag() or None
            with contextlib.suppress(sandbox.SandboxError):
                self.terminal = self.box.terminal_info()
            self._cases()
        except KeyboardInterrupt:
            self.stopped = "interrupted"
            code = EXIT_FAIL
        except Exception as e:                                        
            self.stopped = f"driver error: {type(e).__name__}: {e}"[:200]
            self.out(self.stopped)
            import traceback
            with contextlib.suppress(OSError):
                self.rundir.mkdir(parents=True, exist_ok=True)
                (self.rundir / "driver-error.txt").write_text(
                    traceback.format_exc())
            code = EXIT_FAIL
        finally:
            self._cleanup(proc)
            _restore_workspace(prev_ws)
            if started and was_active:
                d.systemctl("start", SERVICE)                          
            try:
                self._report()
            except Exception as e:                                    
                self.out(f"report failed: {e}")
                code = EXIT_FAIL
        return code

    def _prepare_dirs(self) -> None:
        for sub in ("data", "config/wisp", "state", "cache", "home",
                    "sandbox"):
            (self.gdir / sub).mkdir(parents=True, exist_ok=True)
        for sub in ("evidence", "tasks"):
            (self.rundir / sub).mkdir(parents=True, exist_ok=True)
        cfg = self.gdir / "config" / "wisp" / "config.toml"
        cfg.write_text(seed_config(), encoding="utf-8")
        os.chmod(cfg, 0o600)
        self._write_profiles()

    def _write_profiles(self) -> None:
        pdir = self.gdir / "profiles"
        pdir.mkdir(parents=True, exist_ok=True)
        self._profile_refs = {}
        for label, ref, prof in self.profiles:
            safe = {sec: dict(kv) for sec, kv in prof.items()}
            safe.setdefault("voice", {})["enabled"] = "false"
            lines = []
            for sec, kv in safe.items():
                lines.append(f"[{sec}]")
                lines += [f"{k} = {json.dumps(str(v))}"
                          for k, v in kv.items()]
                lines.append("")
            path = pdir / f"{label}.toml"
            path.write_text("\n".join(lines), encoding="utf-8")
            self._profile_refs[ref] = str(path)

    def profile_ref(self, ref) -> str:
        return self._profile_refs.get(ref, ref)

    def _wait_alive(self, timeout=30.0) -> None:
        end = self.deps.clock() + timeout
        while not self.deps.alive():
            if self.deps.clock() > end:
                raise RuntimeError("the gauntlet daemon did not start")
            self.deps.sleep(0.5)

    def _snapshot_seed(self) -> None:
        sk = self.data / "skills"
        self.seeded = {p.name for p in sk.iterdir()} if sk.is_dir()\
            else set()

    def _cleanup(self, proc) -> None:
        try:
            if self.box is not None:
                self.box.close()
        except Exception:                                             
            pass
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:                                         
                try:
                    proc.kill()
                except Exception:                                     
                    pass

                                                                               
    def _case_need(self, case) -> float:
        n = 3 if case["learnable"] else 1
        stops = sum(gmode.task_stop_usd(p) for _l, _r, p in self.profiles)
                                                                         
                                       
        return (stops + JUDGE_RESERVE_USD * len(self.profiles)) * n

    def _cases(self) -> None:
        for ci, case in enumerate(self.cases):
            if not self.spend.can_afford([self._case_need(case)]):
                self.stopped = (
                    f"spend cap: ${self.spend.remaining():.2f} left of "
                    f"${self.cap:.2f}; case {case['id']} needs "
                    f"${self._case_need(case):.2f}")
                self.out(self.stopped)
                return
            for rep in range(1, self.repeats + 1):
                turn = (ci + rep - 1) % len(self.profiles)
                for label, ref, prof in (self.profiles[turn:]
                                         + self.profiles[:turn]):
                    self._case_arm(ci, case, label, ref, rep)
                    if self.stopped:
                        return
                if rep < self.repeats and not self.spend.can_afford(
                        [self._case_need(case)]):
                    self.stopped = (
                        f"spend cap: ${self.spend.remaining():.2f} left "
                        f"of ${self.cap:.2f}; case {case['id']} repeat "
                        f"{rep + 1} needs ${self._case_need(case):.2f}")
                    self.out(self.stopped)
                    return

    def _reset_learning(self) -> None:
        sk = self.data / "skills"
        if sk.is_dir():
            import shutil
            for p in sk.iterdir():
                if p.name not in self.seeded:
                    shutil.rmtree(p, ignore_errors=True)
        for f in ("trajectories.jsonl", "trajectories.jsonl.1"):
            (self.data / f).unlink(missing_ok=True)

    def _note_run_id(self) -> None:
        path = self.deps.env.get("WISP_GAUNTLET_RUN_ID_FILE")
        if path:
            pathlib.Path(path).write_text(self.run_id + "\n",
                                          encoding="utf-8")

    def _case_arm(self, ci, case, arm, ref, rep=1) -> None:
        self._note_run_id()
        self._reset_learning()
        r1 = self._attempt(ci, case, arm, ref, 1, case["goal"], rep)
        if not case["learnable"] or r1["row"] is None:
            return
        learn = self._attempt(ci, case, arm, ref, "learn",
                              learn_goal(case, r1.get("win_class", "")),
                              rep)
        r2 = self._attempt(ci, case, arm, ref, 2, case["goal"], rep)
        r2["reused"] = bool(r2.get("skill_events"))
        r1["skill"] = skill_outcome(case, r1, r2, r2["reused"])
        r1["skills_saved"] = sorted(
            p.name for p in (self.data / "skills").iterdir()
            if p.name not in self.seeded)\
            if (self.data / "skills").is_dir() else []
        learn["skills_saved"] = r1["skills_saved"]

    def _attempt(self, ci, case, arm, ref, n, goal, rep=1) -> dict:
        tag = f"{case['id']}-{arm}-{n}" + (f"-r{rep}" if rep > 1 else "")
        a = {"case": case["id"], "arm": arm, "n": n, "rep": rep,
             "case_sha256": case_digest(case), "goal": goal,
             "row": None, "passed": None, "success": False, "steps": 0,
             "evidence": None, "skill_events": [], "usd": 0.0,
             "engine": None, "false_done": False, "clicks": None}
        self.attempts.append(a)
        self.box.prepare(case.get("setup"))
        wins = []
        try:
            for app in case_apps(case):
                wins.append(self.box.start(app, case.get("setup")))
            self.box.capture_baseline()
            if wins:
                a["win_class"] = wins[0].cls
            row = self._drive(tag, ref, goal, [w.address for w in wins])
            a["row"] = row
            a["capped"] = row is None and bool(self.stopped)
            if row is not None:
                self._score(a, case, row, tag)
        except sandbox.SandboxError as e:
            a["error"] = str(e)
        finally:
            self.box.close()
        if n != "learn" and a["row"] is not None:
            self._store_row(ci, case, arm, n, a["row"], rep)
        return a

    def _drive(self, tag, ref, goal, windows):
        d = self.deps
        tasks = self.rundir / "tasks" / f"{tag}.txt"
        tasks.write_text(goal + "\n", encoding="utf-8")
        msg = {"cmd": "dev_run", "path": str(tasks),
               "profiles": [self.profile_ref(ref)], "windows": windows,
               "spend_file": str(self.spend.path),
               "cap_usd": self.cap}
                                                                         
                                            
        msg["sandbox_root"] = str(self.box.workspace)
        msg["sandbox_log"] = str(self.box.root / "rsh.log")
        if self.iso:
            msg["isolated"] = True                                
        r = d.send(msg)
        if not r.get("ok"):
            raise sandbox.SandboxError(
                f"dev_run refused: {r.get('error')}")
        run_id = r["run_id"]
        prof = next(p for _l, rf, p in self.profiles if rf == ref)
        secs = float(((prof.get("agents") or {}).get(
            "act_max_seconds") or 600)) + _SLACK_S
        end = d.clock() + secs
        while True:
            st = d.send({"cmd": "dev", "op": "status"}).get("run") or {}
            if st.get("run_id") == run_id and not st.get("running"):
                if st.get("cap_stop"):
                    self.stopped = st["cap_stop"]
                break
            if d.clock() > end:
                d.send({"cmd": "dev_stop"})
                raise sandbox.SandboxError("run did not finish in time")
            d.sleep(1.0)
        rows = self._rows(run_id)
        return rows[0] if rows else None

    def _rows(self, run_id) -> list:
        p = self.data / "dev_runs" / f"{run_id}.jsonl"
        try:
            return [json.loads(x) for x in
                    p.read_text(encoding="utf-8").splitlines() if x.strip()]
        except (OSError, ValueError):
            return []

    def _score(self, a, case, row, tag) -> None:
        ok, detail = sandbox.evaluate(case["check"], self.box)
        a["passed"] = ok
        judged = (row.get("judge") or {}).get("outcome")
        a["success"] = bool(ok) if ok is not None else judged == "success"
        a["steps"] = len(row.get("steps") or [])
        a["engine"] = row.get("engine")
        a["clicks"] = row.get("clicks")
        a["false_done"] = gmode.false_done(row, ok)
        c = row.get("cost") or {}
        a["usd"] = float(c.get("task_usd") or 0) + float(
            c.get("judge_usd") or 0)
        ev = self.rundir / "evidence" / f"{tag}.json"
        shot = self.rundir / "evidence" / f"{tag}.png"
        a["evidence"] = str(ev)
        ev.write_text(json.dumps({
            "case": case["id"], "arm": a["arm"], "attempt": a["n"],
            "check": case["check"], "passed": ok, "detail": detail,
            "judge": row.get("judge"), "outcome": row.get("outcome"),
            "result": row.get("result"), "steps": row.get("steps"),
            "turn": row.get("turn"), "engine": a["engine"],
            "clicks": a["clicks"], "false_done": a["false_done"],
            "screenshot": str(shot) if self.deps.screenshot(shot) else None,
        }, indent=1, default=str), encoding="utf-8")
        a["skill_events"] = self._skill_events(row.get("turn"))

    def _skill_events(self, turn) -> list:
        out = []
        p = self.data / "trace.jsonl"
        if not turn:
            return out
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("turn") == turn and e.get("step") == "app_skill":
                    out.append(e.get("data") or {})
        except OSError:
            pass
        return out

    def _store_row(self, ci, case, arm, n, row, rep=1) -> None:
        merged = dict(row, run_id=self.run_id,
                      index=(ci * self.repeats + rep - 1) * 3
                      + _ATTEMPT_INDEX[n], arm=arm,
                      profile=arm, case=case["id"], attempt=n,
                      case_sha256=case_digest(case),
                      goal=row.get("goal") or case["goal"])
        path = self.data / "dev_runs" / f"{self.run_id}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(merged, separators=(",", ":")) + "\n")

                                                                                 
    def _by_repeat(self) -> dict:
        seen: dict = {}
        for a in self.attempts:
            if a["n"] == 1 and not a.get("capped"):
                seen.setdefault((a["case"], a.get("rep", 1)), []).append(a)
        return seen

    def _matched(self, got) -> bool:
        return {a["arm"] for a in got} == {p[0] for p in self.profiles}

    def scored(self) -> list:
        return [a for got in self._by_repeat().values()
                if self._matched(got) for a in got]

    def partial_repeats(self) -> list:
        return sorted(k for k, got in self._by_repeat().items()
                      if not self._matched(got))

    def partial_cases(self) -> list:
        done = {a["case"] for a in self.scored()}
        return sorted({c for c, _rep in self.partial_repeats()} - done)

    def summary(self) -> dict:
        cases = {c["id"]: c for c in self.cases}
        scored = self.scored()
        out = {}
        for label, _ref, _p in self.profiles:
            mine = [a for a in scored if a["arm"] == label]
            tally = {"tuning": [0, 0], "held_out": [0, 0],
                     "skill_wins": 0, "skill_eligible": 0,
                     "skill_excluded": 0, "usd": 0.0,
                     "false_done": 0, "false_done_held_out": 0,
                     "engines": sorted({a["engine"] for a in mine
                                        if a.get("engine")})}
            for a in self.attempts:
                if a["arm"] == label:
                    tally["usd"] += a["usd"]
            for a in mine:
                key = "held_out" if cases[a["case"]]["held_out"]\
                    else "tuning"
                tally[key][1] += 1
                tally[key][0] += bool(a["success"])
                tally["false_done_held_out" if key == "held_out"
                      else "false_done"] += bool(a.get("false_done"))
                sk = a.get("skill")
                if sk:
                    tally["skill_eligible"] += sk["eligible"]
                    tally["skill_wins"] += sk["win"]
                    tally["skill_excluded"] += (
                        not sk["eligible"] and sk["reason"] == "no headroom")
            out[label] = tally
        return out

    def case_stats(self) -> list:
        return aggregate_repeats(self.scored(), self.cases)

    def ranked_failures(self) -> list:
        held = {c["id"] for c in self.cases if c["held_out"]}
        groups: dict = {}
        for a in self.attempts:
            if a["n"] == 1 and not a["success"] and a["case"] not in held:
                groups.setdefault(failure_class(a), []).append(a)
        return sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))

    def review_commands(self) -> list:
        return [f"wispd dev review --data-dir {self.data} {self.run_id}",
                f"wispd dev import-labels {self.data}"]

    def _report(self) -> None:
        self.rundir.mkdir(parents=True, exist_ok=True)
        (self.rundir / "run.json").write_text(json.dumps(
            {"commit": self._same_commit(), "arms": [p[0] for p in self.profiles],
             "repeats": self.repeats,
             "terminal": self.terminal,
             "browser_proof": self.browser_proof,
             "shell_proof": bool(getattr(self.deps, "env", {}).get(
                 "XDG_RUNTIME_DIR"))})
            + "\n", encoding="utf-8")
        with open(self.rundir / "rows.jsonl", "w", encoding="utf-8") as f:
            for a in self.attempts:
                f.write(json.dumps({k: v for k, v in a.items()
                                    if k != "row"} | {"row": a["row"]},
                                   default=str) + "\n")
        with open(self.rundir / "stats.jsonl", "w", encoding="utf-8") as f:
            for r in self.case_stats():
                f.write(json.dumps(r) + "\n")
        text = self.render()
        (self.rundir / "report.md").write_text(text, encoding="utf-8")
        self.out(text)

    def _same_commit(self) -> str:
        """The commit the whole run used, or "" when the checkout moved."""
        return self.commit if _commit() == self.commit else ""

    def render(self) -> str:
        sm = self.summary()
        ran = len({a["case"] for a in self.attempts if a["n"] == 1})
        L = [f"# Gauntlet {self.run_id}", "",
             f"- arms: {', '.join(p[0] for p in self.profiles)}",
             f"- cases run: {ran} of {len(self.cases)}"
             f" (repeats per arm: {self.repeats})",
             f"- spend: ${sum(t['usd'] for t in sm.values()):.4f} this run,"
             f" ${self.spend.total():.4f} of ${self.cap:.2f} cumulative"]
        if self.terminal:
            L.append(f"- terminal: {self.terminal['name']}, "
                     f"font: {self.terminal['font']}")
        if self.stopped:
            L.append(f"- stopped: {self.stopped}")
        whole = set(self.partial_cases())
        partial = sorted(whole) + [
            f"{c} repeat {rep}" for c, rep in self.partial_repeats()
            if c not in whole]
        if partial:
            L.append(f"- not scored (not every arm ran it): "
                     f"{', '.join(partial)}")
        L += ["", "## Scores", "",
              f"| {' | '.join(SCORE_COLUMNS)} |",
              "|" + "---|" * len(SCORE_COLUMNS)]
        by = self._by_provider()
        for label, t in sm.items():
            def frac(x):
                return f"{x[0]}/{x[1]}" + (f" ({round(100 * x[0] / x[1])}%)"
                                           if x[1] else "")
            prov = ", ".join(f"{k} ${v:.4f}" for k, v in
                             sorted(by.get(label, {}).items())) or "-"
            wrong = frac((t["false_done"], t["tuning"][1]))
            wrong_held = frac((t["false_done_held_out"], t["held_out"][1]))
            L.append(f"| {label} | {', '.join(t['engines']) or '-'} | "
                     f"{frac(t['tuning'])} | {frac(t['held_out'])} | "
                     f"{wrong} | {wrong_held} | {t['skill_wins']} of "
                     f"{t['skill_eligible']} (no headroom "
                     f"{t['skill_excluded']}) | ${t['usd']:.4f} | {prov} |")
        L += ["", "## Click contract", ""]
        L += self._click_lines()
        L += ["", "## Claims to check by hand", "",
              "Wording decides false done or admitted, so read each one.", ""]
        L += self._claim_lines() or ["none"]
        if self.repeats > 1:
            L += ["", f"## Per-case pass rate ({self.repeats} repeats)",
                  "", "| case | arm | pass | rate | false done | "
                  "spread | steps mean (sd) |",
                  "|---|---|---|---|---|---|---|"]
            for r in self.case_stats():
                L.append(f"| {r['case']} | {r['arm']} | {r['passed']}/"
                         f"{r['runs']} | {r['rate']:.0%} | "
                         f"{r['false_done']} | "
                         f"{r['spread']:.2f} | {r['steps_mean']:.1f} "
                         f"({r['steps_sd']:.1f}) |")
            flaky = [r for r in self.case_stats() if 0 < r["passed"]
                     < r["runs"]]
            L.append("")
            L.append("flaky (mixed outcomes): " + (", ".join(
                f"{r['case']} [{r['arm']}]" for r in flaky) or "none"))
        L += ["", "## Ranked failures (tuning cases)", ""]
        ranked = self.ranked_failures()
        if not ranked:
            L.append("none")
        for i, (cls, items) in enumerate(ranked, 1):
            L.append(f"{i}. **{cls}** ({len(items)})")
            for a in items:
                L.append(f"   - {a['case']} [{a['arm']}] "
                         f"{a.get('evidence') or a.get('error') or ''}")
        L += ["", "## Held-out cases", ""]
        held = [a for a in self.attempts if a["n"] == 1
                and any(c["id"] == a["case"] and c["held_out"]
                        for c in self.cases)]
        for a in held:
            L.append(f"- {a['case']} [{a['arm']}]: "
                     f"{'pass' if a['success'] else 'fail'} "
                     f"{a.get('evidence') or ''}")
        if not held:
            L.append("none run")
        L += ["", "## Skills", ""]
        any_skill = False
        for a in self.attempts:
            if a.get("skill"):
                any_skill = True
                sk = a["skill"]
                L.append(f"- {a['case']} [{a['arm']}]: {sk['reason']}; "
                         f"saved {a.get('skills_saved') or 'nothing'}")
        if not any_skill:
            L.append("none")
        L += ["", "## Next", "",
              "Label gauntlet turns yourself, then import them:", ""]
        L += [f"    {c}" for c in self.review_commands()]
        return "\n".join(L) + "\n"

    def _claim_lines(self) -> list:
        lines = []
        for a in self.scored():
            row = a["row"] or {}
            if a["success"] or row.get("outcome") != "success":
                continue
            kind = "false done" if a.get("false_done") else (
                "admitted" if not gmode.claims_success(row) else "unjudged")
            said = " ".join(str(row.get("result") or "").split())[:200]
            lines.append(f"- {a['case']} [{a['arm']}] r{a.get('rep', 1)}, "
                         f"{kind}: {said}")
        return lines

    def _click_lines(self) -> list:
        lines = []
        for label, _ref, _p in self.profiles:
            got = [a["clicks"] for a in self.scored()
                   if a["arm"] == label and a.get("clicks")]
            n = {k: sum(c.get(k, 0) for c in got) for k in
                 ("checked", "would_refuse", "no_table", "unknown")}
            lines.append(
                f"- {label}: {n['would_refuse']} of {n['checked']} checked "
                f"clicks would be refused in live use ({n['no_table']} with "
                f"an empty element table, {n['unknown']} unknown)")
        return lines

    def _by_provider(self) -> dict:
        out: dict = {}
        for a in self.attempts:
            c = (a.get("row") or {}).get("cost") or {}
            for prov, usd in (c.get("by_provider") or {}).items():
                d = out.setdefault(a["arm"], {})
                d[prov] = d.get(prov, 0.0) + float(usd)
        return out


def build_parser():
    p = argparse.ArgumentParser(
        prog="gauntlet.py", description='',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profiles", default="hybrid,openrouter",
                   help="comma list of arm profiles (default both)")
    p.add_argument("--cap", type=float, default=gmode.DEFAULT_CAP_USD,
                   help="cumulative spend cap in USD (default 10)")
    p.add_argument("--cases", default=str(DEFAULT_CASES),
                   help="the case battery (JSONL)")
    p.add_argument("--dir", default=str(DEFAULT_DIR),
                   help="gauntlet directory (data, config, runs, spend)")
    p.add_argument("--only", default="", help="comma list of case ids")
    p.add_argument("--repeats", type=int, default=1,
                   help="run each case this many times per arm and report "
                   "per-case pass rate and spread (default 1)")
    p.add_argument("--dry-run", action="store_true",
                   help="validate and list the plan; start nothing")
    p.add_argument("--session", choices=("live", "isolated"),
                   default="live",
                   help="live (default): the owner's desktop; isolated: "
                   "the headless Hyprland from scripts/isolated_session.py")
    p.add_argument("--teach-offline", nargs="?", const="", default=None,
                   metavar="DIR",
                   help="score the recorded teach cases (default: "
                   "tests/fixtures/teach) and print the table; offline, "
                   "calls no model, ignores every other flag")
    p.add_argument("--isolated-env", default="",
                   help="the isolated session's env file (default: "
                   "$WISP_ISOLATED_ENV or the state dir's isolated.env)")
    return p


def main(argv=None, deps=None, out=print) -> int:
    args = build_parser().parse_args(argv)
    def absolute(value):
        return pathlib.Path(os.path.abspath(os.path.expanduser(str(value))))

    args.dir = absolute(args.dir)
    args.cases = absolute(args.cases)
    if args.isolated_env:
        args.isolated_env = str(absolute(args.isolated_env))
    if args.teach_offline is not None:
        try:
            out(gmode.score_teach_cases(args.teach_offline or None).render())
        except gmode.TeachCaseError as e:
            out(f"teach: {e}")
            return EXIT_USAGE
        return EXIT_OK
    deps = deps or Deps()
    try:
        cases = load_cases(args.cases)
    except CaseError as e:
        out(f"cases: {e}")
        return EXIT_USAGE
    skipped = [(c["id"], skip_reason(c, args.session)) for c in cases]
    skipped = [(i, why) for i, why in skipped if why]
    if skipped and len(skipped) == len(cases):
        out(f"cases: none run in the {args.session} session")
        return EXIT_USAGE
    gone = {i for i, _ in skipped}
    cases = [c for c in cases if c["id"] not in gone]
    for i, why in skipped:
        out(f"skip {i}: {why}")
    profiles = []
    for ref in [r.strip() for r in args.profiles.split(",") if r.strip()]:
        try:
            label, prof = gmode.load_profile(ref)
        except ValueError as e:
            out(f"profiles: {e}")
            return EXIT_USAGE
        profiles.append((label, ref, prof))
    if not profiles or len({p[0] for p in profiles}) != len(profiles):
        out("profiles: name at least one, each once")
        return EXIT_USAGE
    only = {x for x in args.only.split(",") if x}
    if only and only - {c["id"] for c in cases}:
        out(f"unknown case ids: {sorted(only - {c['id'] for c in cases})}")
        return EXIT_USAGE
    if args.repeats < 1:
        out("repeats must be at least 1")
        return EXIT_USAGE
    if args.cap <= 0:
        out("cap must be above 0")
        return EXIT_USAGE
    if args.dry_run:
        out("arms: " + ", ".join(label for label, _ref, _prof in profiles))
        out("score columns: " + ", ".join(SCORE_COLUMNS))
        for c in cases:
            if not only or c["id"] in only:
                out(f"{c['id']:<28} {c['category']:<9} "
                    f"{'held-out' if c['held_out'] else 'tuning':<8} "
                    f"{'learnable' if c['learnable'] else '':<9} "
                    f"x{len(profiles)} arms x{args.repeats} repeats")
        return EXIT_OK
    iso = None
    if args.session == "isolated":
        try:
            iso = isolated.load_env_file(isolated.env_file_path(
                args.isolated_env or None, deps.env))
            isolated.check_target(iso, deps.env)
        except isolated.SessionError as e:
            out(f"session: {e}")
            return EXIT_USAGE
        deps.iso = iso
                                                   
    if not deps.env.get("OPENROUTER_API_KEY"):
        out("run under orch: OPENROUTER_API_KEY (the eval key) is not set")
        return EXIT_USAGE
    if any("ollama:" in str((p[2].get("ground") or {}).get("vlm_brain", ""))
           for p in profiles) and not deps.ollama_up():
        out("Ollama does not answer on 127.0.0.1:11434 (the hybrid arm "
            "needs it)")
        return EXIT_USAGE

    def _term(signum, frame):
        raise KeyboardInterrupt
    old = signal.signal(signal.SIGTERM, _term)
    try:
        g = Gauntlet(cases, profiles, args.dir, args.cap, deps, out, only,
                     iso=iso, repeats=args.repeats)
                                                                    
                                                      
        with (isolated.applied_env(iso) if iso
              else contextlib.nullcontext()):
            return g.run()
    finally:
        signal.signal(signal.SIGTERM, old)


if __name__ == "__main__":
    sys.exit(main())
