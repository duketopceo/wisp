import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

from . import config, framing, private, util

SCOPE_PREFIX = "wisp-task-"
_SCOPE_RE = re.compile(r"\bwisp-task-([A-Za-z0-9_.-]+?)\.scope\b")


def _scope_unit(task_id: str) -> str:
    return f"{SCOPE_PREFIX}{task_id}.scope"


def _slug(text: str) -> str:
    return util.slug(text, max_len=32, default="task")


def _log_line(rec: dict, tasks_file=config.TASKS_FILE) -> None:
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
                                                                         
                                                            
    with _WORK_LOCK:
        with tasks_file.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        try:
            _render_work_index(tasks_file)
        except OSError:
                                                                       
                                                             
            pass


WORK_FILE = "WORK.md"
LEARNED_CAP = 240
MAX_INPUT = 800


def _one_line(text: str, cap: int = LEARNED_CAP) -> str:
    s, _ = framing.clean(str(text or ""), cap)
    return " ".join(s.split())


def learned_from(text: str) -> str:
    for line in reversed((text or "").splitlines()):
        head, sep, rest = line.strip().partition(":")
        if sep and head.strip().upper() == "LEARNED":
            return _one_line(rest)
    return ""


def learned_for(rec: dict, log_dir, status: str = "") -> str:
    try:
        log = pathlib.Path(log_dir) / f"{rec.get('id') or rec.get('name')}"
        log = log.with_suffix(".log")
        with log.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 64 * 1024))
            txt = f.read().decode(errors="replace")
    except OSError:
        txt = ""
    got = learned_from(txt)
    if got:
        return got
    if (status or rec.get("status") or "") not in ("done", ""):
        return _one_line(rec.get("error") or "")
    return ""


def _index_rows(tasks_file=config.TASKS_FILE) -> list:
    rows = [r for r in _latest(tasks_file)
            if r.get("task") and r.get("kind") in (None, "session")]
                                                                           
                                                                           
    rows.reverse()
    rows.sort(key=lambda r: str(r.get("started") or r.get("ts") or ""),
              reverse=True)
    return rows


_WORK_LOCK = threading.Lock()


def _render_work_index(tasks_file) -> None:
    path = pathlib.Path(tasks_file).parent / WORK_FILE
    rows = _index_rows(tasks_file)
    lines = ["# Work", "",
             "One line per run, newest first. Rendered from the task "
             "records; edit the records, not this file.", ""]
    for r in rows:
        date = str(r.get("started") or r.get("ts") or "")[:10]
        task = _one_line(r.get("task"), 120)
        name = r.get("name") or r.get("id") or "?"
        status = _state_of(r)
        out = _one_line(r.get("out_dir"), 120)
        parts = [f"- {date} · {task} — `{name}` {status}"]
        if out:
            parts.append(f"out: {out}")
        learned = _one_line(r.get("learned"))
        if learned:
            parts.append(f"learned: {learned}")
        lines.append(" · ".join(parts))
    if not rows:
        lines.append("- (no runs yet)")
                                                                     
                                                                       
    tmp = path.with_name(f".{WORK_FILE}.{os.getpid()}."
                         f"{threading.get_ident()}.tmp")
    try:
        tmp.write_text("\n".join(lines) + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _records(tasks_file=config.TASKS_FILE) -> list:
    try:
        lines = tasks_file.read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
                                                                     
                                                                    
            continue
    return out


def record_process(proc_id: str, pid: int, scope: str = "",
                   tasks_file=config.TASKS_FILE) -> dict:
    rec = {"id": proc_id, "name": proc_id, "kind": "acp_process",
           "pid": pid, "pstart": _pstart(pid),
           "scope": scope or _scope_unit(proc_id),
           "status": "running", "ts": datetime.now(timezone.utc).isoformat()}
    _log_line(rec, tasks_file)
    return rec


def record_session(name: str, task: str, acp_process: str,
                   session_id: str = "", model: str = "", cwd: str = "",
                   tasks_file=config.TASKS_FILE, **extra) -> dict:
    rec = {"id": name, "name": name, "task": task, "kind": "session",
           "acp_process": acp_process, "session_id": session_id,
           "model": model, "cwd": cwd, "stop_reason": None,
           "status": "running", "refused_count": 0,
           "ts": datetime.now(timezone.utc).isoformat(), **extra}
    _log_line(rec, tasks_file)
    return rec


def _proc_running(proc: dict | None) -> bool:
    return bool(proc and proc.get("kind") == "acp_process"
                and proc.get("status") == "running"
                and _alive(proc.get("pid", -1), proc.get("pstart", "")))


def _proc_stat(pid: int) -> tuple[str, str] | None:
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
        tail = stat.rsplit(")", 1)[-1].split()
        return tail[0], tail[19]
    except (OSError, IndexError):
        pass
    if pathlib.Path("/proc/self").exists():
        return None
    try:
        out = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)],
                             capture_output=True, text=True,
                             timeout=2).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    if len(out) < 2:
        return None
    return out[0][0], "-".join(out[1:])


def _pstart(pid: int) -> str:
    st = _proc_stat(pid)
    return st[1] if st else ""


def _proc_ppid(pid: int) -> int:
    if pid <= 1:
        return 0
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
        tail = stat.rsplit(")", 1)[-1].split()
        return int(tail[1])
    except (OSError, IndexError, ValueError):
        return 0


def _proc_cgroup(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        return pathlib.Path(f"/proc/{pid}/cgroup").read_text(errors="replace")
    except OSError:
        return ""


def _proc_environ(pid: int) -> dict[str, str]:
    if pid <= 0:
        return {}
    if pid == os.getpid():
        return dict(os.environ)
    try:
        raw = pathlib.Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    env: dict[str, str] = {}
    for item in raw.split(b"\x00"):
        if not item or b"=" not in item:
            continue
        k, v = item.split(b"=", 1)
        env[k.decode(errors="replace")] = v.decode(errors="replace")
    return env


def classify_peer(peer: dict | None, tasks_file=config.TASKS_FILE) -> dict:
    unmarked = {"marked": False, "verified": False, "spoofed": False,
                "task_id": None, "reason": ""}
    if not isinstance(peer, dict) or peer.get("pid") is None:
        return unmarked
    try:
        pid = int(peer["pid"])
    except (TypeError, ValueError):
        return unmarked
    if pid <= 0:
        return unmarked

    recs = _latest(tasks_file)
    by_id = {r["id"]: r for r in recs if r.get("id")}
    by_scope = {r["scope"]: r for r in recs if r.get("scope") and r.get("id")}
    by_pid = {
        int(r["pid"]): r for r in recs
        if isinstance(r.get("pid"), int) and r.get("pid") > 0
        and r.get("status") == "running" and r.get("id")
    }

                                                                           
    chain: list[int] = []
    seen: set[int] = set()
    cur = pid
    max_hops = 32 if (recs or "ppid" in peer) else 1
    while cur > 1 and cur not in seen and len(chain) < max_hops:
        seen.add(cur)
        chain.append(cur)
        if cur == pid and isinstance(peer.get("ppid"), int):
            cur = int(peer["ppid"])
        else:
            cur = _proc_ppid(cur)

                                                                     
    for p in chain:
        cg = (str(peer["cgroup"])
              if p == pid and peer.get("cgroup") is not None
              else _proc_cgroup(p))
        if not cg:
            continue
        for scope_name, rec in by_scope.items():
            if scope_name in cg:
                return {"marked": True, "verified": True, "spoofed": False,
                        "task_id": rec["id"], "reason": "cgroup_scope"}
        m = _SCOPE_RE.search(cg)
        if m:
            tid = m.group(1)
            rec = by_id.get(tid)
            if rec is not None:
                return {"marked": True, "verified": True, "spoofed": False,
                        "task_id": rec["id"], "reason": "cgroup_scope"}
            return {"marked": True, "verified": False, "spoofed": True,
                    "task_id": None, "reason": "unregistered_scope"}

                                                                       
    for p in chain:
        rec = by_pid.get(p)
        if rec is not None:
            rec_pstart = rec.get("pstart", "")
            actual_pstart = _pstart(p)
            if not rec_pstart or not actual_pstart or rec_pstart == actual_pstart:
                return {
                    "marked": True, "verified": True, "spoofed": False,
                    "task_id": rec["id"],
                    "reason": "task_pid" if p == pid else "task_ancestry",
                }

                                                                           
    for p in chain:
        env = (peer["env"]
               if p == pid and isinstance(peer.get("env"), dict)
               else _proc_environ(p))
        tid = str((env or {}).get("WISP_TASK_ID") or "").strip()
        if not tid:
            continue
        rec = by_id.get(tid)
        if rec is not None and rec.get("kind") == "session":
                                                                   
            if _proc_running(by_id.get(rec.get("acp_process"))):
                return {"marked": True, "verified": True, "spoofed": False,
                        "task_id": rec["id"], "reason": "env_verified"}
        elif rec is not None and rec.get("status") == "running":
            rpid = int(rec.get("pid") or -1)
            rpstart = rec.get("pstart", "")
            if rpid in seen or (rpid > 0 and _alive(rpid, rpstart)):
                return {"marked": True, "verified": True, "spoofed": False,
                        "task_id": rec["id"], "reason": "env_verified"}
        return {"marked": True, "verified": False, "spoofed": True,
                "task_id": None, "reason": "unregistered_task_id"}

    return unmarked


def record_refusal(task_id: str, cmd: str,
                   tasks_file=config.TASKS_FILE) -> int:
    rec = _find(task_id, tasks_file)
    if not rec:
        return 0
    targets = [rec]
    if rec.get("kind") == "acp_process":
                                                                  
                                                                    
        sess = [r for r in _latest(tasks_file)
                if r.get("kind") == "session" and r.get("status") == "running"
                and r.get("acp_process") == rec["id"]]
        targets = sess or [rec]
    count = 0
    for t in targets:
        count = int(t.get("refused_count") or 0) + 1
        cmds = list(t.get("refused_cmds") or [])
        if cmd:
            cmds.append(str(cmd))
        _log_line({
            "id": t["id"],
            "name": t["name"],
            "refused_count": count,
            "refused_cmds": cmds,
        }, tasks_file)
    return count


def _alive(pid: int, pstart: str = "") -> bool:
    if pid <= 0:                                                      
        return False
    st = _proc_stat(pid)
    if st:
        if st[0] == "Z":
            return False
        if pstart and st[1] != pstart:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError, PermissionError, OverflowError):
        return False


def status(name: str, tasks_file=config.TASKS_FILE,
           log_dir=config.TASK_LOGS) -> str:
    _reap()
    rec = _find(name, tasks_file)
    if not rec:
        return f"SKIP (no task {name!r})"
    tail = _tail(log_dir / f"{rec['id']}.log")
    state = _state_of(rec)
    return f"TASK {rec['name']} [{state}] {tail}".strip()


def _latest(tasks_file=config.TASKS_FILE) -> list:
    merged: dict = {}
    for rec in _records(tasks_file):
        key = rec.get("id") or rec.get("name")
        if not key:
            continue
        cur = merged.setdefault(key, {"started": rec.get("ts", "")})
        cur.update(rec)
    return list(merged.values())


def _state_of(rec: dict) -> str:
    status = rec.get("status", "exited")
    if rec.get("kind") == "session":
        return status                                                         
    if status == "running":
        return "running" if _alive(rec.get("pid", -1),
                                   rec.get("pstart", "")) else "exited"
    return status


def _tail(log: pathlib.Path) -> str:
    try:
        with log.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 4096))
            data = f.read().decode(errors="replace")
    except OSError:
        return ""
    lines = [l for l in data.splitlines() if l.strip()]
    return lines[-1][:160] if lines else ""


def _find(name: str, tasks_file=config.TASKS_FILE) -> dict | None:
    name = name.strip().lower()
    for rec in reversed(_latest(tasks_file)):
        if rec.get("name", "").lower() == name\
                or rec.get("id", "").lower() == name:
            return rec
    return None


def _running(tasks_file=config.TASKS_FILE) -> list:
    recs = _latest(tasks_file)
    by_id = {r["id"]: r for r in recs if r.get("id")}
    return [r for r in recs
            if (r.get("status") == "running"
                and _proc_running(by_id.get(r.get("acp_process")))
                if r.get("kind") == "session"
                else r.get("kind") != "acp_process"
                and _alive(r.get("pid", -1), r.get("pstart", "")))]


def _signal(rec: dict, sig: int) -> None:
    pid = rec.get("pid", -1)
    if not _alive(pid, rec.get("pstart", "")):
        return
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _reap_expired(cfg: dict, tasks_file=config.TASKS_FILE,
                  recs: list | None = None) -> list:
    timeout = int(cfg.get("agent", {}).get("task_timeout_s", "1800"))
    if timeout <= 0:
        return []
    now = datetime.now(timezone.utc)
    reaped = []
    for rec in (recs if recs is not None else _latest(tasks_file)):
        kind = rec.get("kind")
        if kind == "acp_process" or rec.get("status") != "running":
            continue
        acp = kind == "session"
        if not acp and not _alive(rec.get("pid", -1), rec.get("pstart", "")):
            continue
                                                                   
        if _elapsed(rec) <= timeout:
            continue
        if acp:
            from . import acp_runtime
            mgr = acp_runtime.manager()
            if mgr is not None and mgr.expire(rec["id"]):
                reaped.append(rec["name"])
            continue
        _signal(rec, signal.SIGTERM)
        _log_line({"id": rec["id"], "name": rec["name"],
                   "status": "timed_out", "ts": now.isoformat()},
                  tasks_file)
        reaped.append(rec["name"])
    return reaped


_SHIM_CODE = (
    "import pathlib,signal,subprocess,sys;"
    "ef=pathlib.Path(sys.argv[1]);"
    "p=subprocess.Popen(sys.argv[2:]);"
    "signal.signal(signal.SIGTERM,lambda s,f:p.terminate());"
    "rc=p.wait();"
    "tmp=ef.with_suffix('.tmp');"
    "tmp.write_text(f'{rc}\\n');"
    "tmp.replace(ef);"
    "sys.exit(rc if rc>=0 else 128-rc)"
)
_EXEC_EXTS = frozenset({
    ".desktop", ".sh", ".bash", ".zsh", ".appimage", ".exe", ".bat", ".cmd",
})


def _exit_file(log_dir: pathlib.Path, task_id: str) -> pathlib.Path:
    return log_dir / f"{task_id}.exit"


def _wrap_exit_shim(cmd: list[str], exit_file: pathlib.Path) -> list[str]:
    return [sys.executable, "-c", _SHIM_CODE, str(exit_file), *cmd]


def _systemd_scope_enabled(cfg: dict) -> bool:
    opt = str((cfg.get("agents") or {}).get("systemd_scope", "")).strip().lower()
    if opt == "false":
        return False
    srun = str(shutil.which("systemd-run") or "")
    if not srun.endswith("systemd-run"):
        return False
    if opt == "true" or os.environ.get("WISP_USE_SYSTEMD_SCOPE") == "1":
        return True
    if "unittest" in sys.modules:
        return False
    xdg_rt = os.environ.get("XDG_RUNTIME_DIR", "")
    return bool(sys.platform.startswith("linux") and xdg_rt
                and (pathlib.Path(xdg_rt) / "systemd" / "private").exists())


def wrap_systemd_scope(cmd: list[str], task_id: str) -> list[str]:
    unit = _scope_unit(task_id)
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect",
            f"--unit={unit}", "--", *cmd]


_WISP_KEY_NAMES = ("OPENROUTER_API_KEY", "GROQ_API_KEY")


def _key_env_names(cfg: dict) -> set[str]:
    names = set(_WISP_KEY_NAMES)
    for section in (cfg or {}).values():
        if not isinstance(section, dict):
            continue
        spec = section.get("key_env")
        if not isinstance(spec, str):
            continue
        for cand in (c.strip() for c in spec.split(",")):
            if cand and not cand.startswith("omaseal://"):
                names.add(cand)
    try:
        if config.ENV_FILE.exists():
            for line in config.ENV_FILE.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    names.add(line.split("=", 1)[0].strip()
                              .removeprefix("export ").strip())
    except OSError:
        pass
    return names


def scrub_env(env: dict, cfg: dict) -> dict:
    allow = {c.strip() for c in
             str((cfg or {}).get("agents", {}).get("env_pass", "")).split(",")
             if c.strip()}
    drop = _key_env_names(cfg) - allow
    return {k: v for k, v in env.items() if k not in drop}


def _infer_cwd(cfg: dict | None = None) -> str | None:
    raw = str(((cfg or {}).get("agents") or {}).get("cwd") or "").strip()
    if raw:
        p = pathlib.Path(os.path.expanduser(raw))
        if p.is_dir():
            return str(p)
    try:
        from . import platform
        win = platform.active_window() or {}
        title = str(win.get("title") or "")
        app = str(win.get("class") or win.get("app") or "").lower()
    except Exception:
        return None
                                                                            
                                                                    
    native = ("code", "cursor", "vscodium", "windsurf", "jetbrains",
              "ghostty", "kitty", "alacritty", "foot", "wezterm", "konsole",
              "terminal", "gnome-terminal", "nautilus", "dolphin", "thunar")
    if not any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", app)
               for name in native):
        return None
    if title:
        captions = ("Cursor", "Visual Studio Code", "Code", "VSCodium",
                    "Windsurf", "Terminal", "Ghostty", "Kitty", "Konsole",
                    "WezTerm", "Alacritty", "Nautilus", "Dolphin", "Thunar")
        pattern = r"""(?P<quote>["']?)(?P<path>~/|/(?:home|Users|workspace|tmp)/)"""
        for match in re.finditer(pattern, title):
            raw = title[match.start("path"):].splitlines()[0]
            quote = match.group("quote")
            if quote:
                if quote not in raw:
                    continue
                raw, suffix = raw.split(quote, 1)
                if suffix.startswith("/"):
                    continue
            candidates = [raw]
            for caption in captions:
                for sep in (" — ", " – ", " - ", " | "):
                    suffix = sep + caption
                    if raw.lower().endswith(suffix.lower()):
                        candidates.append(raw[:-len(suffix)])
            for candidate in candidates:
                try:
                    cand = pathlib.Path(os.path.expanduser(candidate))
                    if cand.is_file():
                        cand = cand.parent
                    if cand.is_dir():
                        return str(cand)
                except (OSError, ValueError):
                    continue
    return None


SCRATCH_MODE = 0o700


def scratch_dir(out_dir) -> pathlib.Path:
    p = pathlib.Path(out_dir).parent / "scratch"
    if p.is_symlink():
        p.unlink()
    p.mkdir(parents=True, exist_ok=True)
    try:
        p.chmod(SCRATCH_MODE)
    except OSError:
        pass
    return p


def spawn(task: str, cfg: dict, tasks_file=config.TASKS_FILE,
          log_dir=config.TASK_LOGS, cwd: str | None = None, *,
          delivers: list[str] | None = None,
          spawned_by: str = "user",
          depth: int = 0,
          routine_id: str | None = None,
          name_hint: str | None = None,
          agent: str | None = None) -> str:
    task = task.strip()
    if not task:
        return "SKIP (empty agent task)"
    _reap()
    _reap_expired(cfg, tasks_file)
    cap = int(cfg.get("agent", {}).get("max_concurrent", "3"))
    if len(_running(tasks_file)) >= cap:
        return (f"SKIP (agent limit: {cap} already running — "
                "cancel one or raise [agent] max_concurrent)")
    name = _slug(name_hint or agent or task)
    base, i = name, 2
    existing = {r.get("name") for r in _records(tasks_file)}
    while name in existing:
        name = f"{base}-{i}"
        i += 1
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"{name}.log"
    out_dir = log_dir / name / "out"
    prompt = task
    if agent:
        from . import agent_home
        agent_home.create(agent)
        home = agent_home.home(agent)
        out_dir = home / "output"
        cwd = cwd or str(home)
        prompt = agent_home.prompt(agent, task)
    else:
        cwd = cwd or _infer_cwd(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
                                                                        
                                                                       
    scratch = None if agent else scratch_dir(out_dir)
    if scratch is not None:
        prompt = (task + "\n\nWhere files go: write what the user asked for "
                  f"to {out_dir} and scratch or intermediate files to "
                  f"{scratch}. Scratch is not a deliverable, and nothing "
                  "in it needs to be listed when you finish.")
    if resolve_runtime(cfg) == "opencode":
        return _spawn_acp(name, task, prompt, cwd or str(out_dir), out_dir,
                          cfg, tasks_file, log_dir, delivers, spawned_by,
                          depth, routine_id, agent,
                          scratch=None if scratch is None else str(scratch))
    exit_f = _exit_file(log_dir, name)
    exit_f.unlink(missing_ok=True)
                                                                  
                                                                 
    model = cfg.get("agents", {}).get("model", "")
    cmd = _runtime_cmd(cfg, model)
    if cmd is None:
        rt = cfg.get("brain", {}).get("agent_runtime", "auto")
        if rt == "auto":
            return ("SKIP (agent runtime 'auto' not on PATH — tried "
                    + "/".join(_AUTO_ORDER) + "; detected: none)")
        return (f"SKIP (agent runtime {rt!r} not on PATH — detected: "
                + (", ".join(detect_runtimes()) or "none") + ")")
    scope = _scope_unit(name)
    shimmed_cmd = _wrap_exit_shim(cmd, exit_f)
    exec_cmd = (wrap_systemd_scope(shimmed_cmd, name)
                if _systemd_scope_enabled(cfg) else shimmed_cmd)
    env = scrub_env(dict(os.environ), cfg)
    env["WISP_TASK_ID"] = name
    env["WISP_OUT_DIR"] = str(out_dir)
    spawn_ts = datetime.now(timezone.utc).isoformat()
    try:
        with log.open("ab") as lf:
            with private.text_stdin(prompt) as fin:
                proc = subprocess.Popen(
                    exec_cmd, stdout=lf, stderr=subprocess.STDOUT,
                    stdin=fin,
                    cwd=cwd or str(out_dir),
                    env=env,
                    start_new_session=True)
    except OSError as e:
        return f"SKIP (agent spawn failed: {e})"
    _EXIT_CODES.pop(proc.pid, None)                                            
    _PROCS.append(proc)                                                
    rec = {
        "id": name, "name": name, "task": task, "pid": proc.pid,
        "pstart": _pstart(proc.pid),
        "scope": scope,
        "cmd": " ".join(cmd), "status": "running",
        "exit_code": None,
        "delivers": list(delivers or []),
        "spawned_by": spawned_by,
        "depth": int(depth),
        "out_dir": str(out_dir),
        "shimmed": True,
        "refused_count": 0,
        "ts": spawn_ts,
    }
    if routine_id:
        rec["routine_id"] = routine_id
    if agent:
        rec["agent"] = _slug(agent)
    _log_line(rec, tasks_file)
    return f"SPAWNED {name} (pid {proc.pid})"


def _spawn_acp(name, task, prompt, cwd, out_dir, cfg, tasks_file, log_dir,
               delivers, spawned_by, depth, routine_id, agent,
               scratch=None) -> str:
    from . import acp_runtime
    mgr = acp_runtime.manager()
    if mgr is None:
        return ("SKIP (agent runtime 'opencode' needs the running daemon: "
                "start wispd)")
    return mgr.start_task(name, task, prompt, cwd, out_dir, delivers,
                          spawned_by, depth, routine_id, agent, cfg,
                          tasks_file, log_dir, scratch=scratch)


def interrupted(tasks_file=config.TASKS_FILE) -> list:
    return [r for r in _latest(tasks_file)
            if r.get("kind") == "session"
            and r.get("status") == "interrupted"]


def run_named(detail: str, cfg: dict, tasks_file=config.TASKS_FILE,
              **spawn_kw) -> str:
    from . import agent_home
    d = agent_home.decode(detail) or {}
    kind = d.get("kind")
    if kind == "create":
        name = d.get("name", "")
        made = agent_home.create(name, d.get("role", ""))
        shown = name
        if d.get("task"):
            out = spawn(d["task"], cfg, tasks_file, agent=name, **spawn_kw)
            if not out.startswith("SPAWNED"):
                return out
            return f"ACTED (0 steps): {shown} is on it."
        return (f"ACTED (0 steps): {shown} is ready. Say tell {shown} what "
                "to do." if made else
                f"ACTED (0 steps): {shown} already exists. Say tell {shown} "
                "what to do.")
    if kind == "tell":
        name, msg = d.get("name", ""), d.get("message", "")
        slug = _slug(name)
        from . import acp_runtime
        mgr = acp_runtime.manager()
        if mgr is not None and mgr.tell(slug, msg.strip()):
            return (f"ACTED (0 steps): {name} is on it. It does that after "
                    "its current step.")
        busy = [r for r in _running(tasks_file) if r.get("agent") == slug]
        if busy:
            agent_home.leave_message(name, msg)
            return (f"ACTED (0 steps): {name} is still working. I left it "
                    "your message for its next run.")
        out = spawn(msg, cfg, tasks_file, agent=name, **spawn_kw)
        return (f"ACTED (0 steps): {name} is on it."
                if out.startswith("SPAWNED") else out)
    if kind == "continue":
        want = _slug(d.get("name") or "")
        pend = [r for r in interrupted(tasks_file)
                if not d.get("name") or want in (r.get("agent"), r["id"])]
        if not pend:
            return "ACTED (0 steps): nothing is waiting to continue."
        from . import acp_runtime
        mgr = acp_runtime.manager()
        if mgr is None:
            return "SKIP (agent runtime needs the running daemon)"
        if len(_running(tasks_file)) >= int(
                cfg.get("agent", {}).get("max_concurrent", "3")):
            return "SKIP (agent limit reached)"
        return mgr.resume(pend[-1])
    if kind == "status":
        running = _running(tasks_file)
        if not running:
            return "ACTED (0 steps): nothing is running."
        parts = [f"{r.get('agent') or r.get('name')}: "
                 f"{str(r.get('task') or '')[:60]}" for r in running]
        return f"ACTED (0 steps): {len(running)} running. " + "; ".join(parts)
    return "SKIP (unknown agent request)"


_PROCS: list = []
_EXIT_CODES: dict[int, int] = {}


def _reap() -> None:
    still: list = []
    for p in _PROCS:
        rc = p.poll()
        if rc is None:
            still.append(p)
        else:
            try:
                _EXIT_CODES[int(p.pid)] = int(rc)
            except (TypeError, ValueError):
                pass
    _PROCS[:] = still


_RUNTIMES = {
    "opencode": ["ori", "opencode", "run"],
    "codex": ["codex", "exec", "-"],
    "claude": ["claude", "-p"],
    "devin": ["devin", "--print", "--prompt-file", "-"],
}
_RUNTIME_BINS = {"opencode": "ori", "codex": "codex",
                 "claude": "claude", "devin": "devin"}
                                                                      
_AUTO_ORDER = ["opencode", "codex", "claude", "devin"]


_RUNTIME_ROOT = None                                                    


def _pinned_state() -> dict:
    from . import probes_agents
    return probes_agents.AgentsProbe(_RUNTIME_ROOT).check(auth=False)


def _pinned_ready() -> bool:
    return _pinned_state().get("state") in ("installed", "ready")


def detect_runtimes() -> dict:
    out = {}
    for rt, b in _RUNTIME_BINS.items():
        if rt == "opencode":
            if _pinned_ready():
                from . import agent_pins
                out[rt] = str(agent_pins.runtime_paths(_RUNTIME_ROOT)["ori"])
        elif shutil.which(b):
            out[rt] = shutil.which(b)
    return out


def resolve_runtime(cfg: dict) -> str:
    rt = cfg.get("brain", {}).get("agent_runtime", "auto")
    if rt != "auto":
        return rt
    for cand in _AUTO_ORDER:
        if (_pinned_ready() if cand == "opencode"
                else shutil.which(_RUNTIME_BINS[cand])):
            return cand
    return ""


def _runtime_cmd(cfg: dict, model: str) -> list | None:
    rt = resolve_runtime(cfg)
    if not rt:
        return None
    template = _RUNTIMES.get(rt, _RUNTIMES["opencode"])
    if not shutil.which(_RUNTIME_BINS.get(rt, "ori")):
        return None
    cmd = list(template)
    if model and rt == "opencode":
        cmd[3:3] = ["--model", model]               
    elif model and rt == "codex":
        cmd[2:2] = ["-m", model]                                    
    elif model and rt == "claude":
        cmd += ["--model", model]
    return cmd


def cancel(name: str, tasks_file=config.TASKS_FILE) -> str:
    _reap()
    rec = _find(name, tasks_file)
    if not rec:
        return f"SKIP (no task {name!r})"
    if rec.get("kind") == "session":
        from . import acp_runtime
        mgr = acp_runtime.manager()
        out = mgr.cancel(rec["id"]) if mgr is not None else None
        return out or f"SKIP ({name} not running)"
    if not _alive(rec.get("pid", -1), rec.get("pstart", "")):
        return f"SKIP ({name} not running)"
    _signal(rec, signal.SIGTERM)
    _log_line({"id": rec["id"], "name": rec["name"], "status": "cancelled",
               "ts": datetime.now(timezone.utc).isoformat()}, tasks_file)
    return f"CANCELLED {name}"


def reap(cfg: dict) -> None:
    _reap()
    _reap_expired(cfg)


def _resolve_exit_code(rec: dict, log_dir: pathlib.Path,
                       pid_reused: bool = False) -> int | None:
    tid = rec.get("id") or rec.get("name") or ""
    pid = rec.get("pid", -1)
                                                                       
                                                                       
    cached = None
    if not pid_reused and isinstance(pid, int):
        cached = _EXIT_CODES.pop(pid, None)
    if tid:
        ef = _exit_file(log_dir, tid)
        if ef.is_file():
            try:
                return int(ef.read_text().strip().splitlines()[-1])
            except (OSError, ValueError, IndexError):
                pass
    if cached is not None:
        return cached
    if rec.get("exit_code") is not None:
        try:
            return int(rec["exit_code"])
        except (TypeError, ValueError):
            pass
    if rec.get("shimmed") and not pid_reused:
                                                                        
        return -int(signal.SIGKILL)
    return None


def verify_deliverables(rec: dict, finished_ts: datetime | None = None,
                        log_dir=config.TASK_LOGS,
                        final_status: str = "done") -> dict:
    tid = rec.get("id") or rec.get("name") or "task"
    out_dir = pathlib.Path(rec.get("out_dir") or (log_dir / tid / "out"))
    task_dir = out_dir.parent
    out_lex = pathlib.Path(os.path.normpath(str(out_dir.absolute())))
    try:
        out_real = out_dir.resolve()
    except OSError:
        out_real = out_lex

    started_str = rec.get("started") or rec.get("ts") or ""
    started_epoch = 0.0
    if started_str:
        try:
            started_epoch = datetime.fromisoformat(started_str).timestamp()
        except ValueError:
            started_epoch = 0.0
    fin_epoch = (finished_ts.timestamp()
                 if finished_ts is not None
                 else datetime.now(timezone.utc).timestamp())

    declared_list = list(rec.get("delivers") or [])
    deliverables: list[dict] = []

    for decl in declared_list:
        decl_str = str(decl).strip()
        if not decl_str:
            continue
        p = pathlib.Path(decl_str)
        if p.is_absolute():
            cand = p
        elif p.parts and p.parts[0] == "out":
            cand = task_dir / p
        else:
            cand = out_dir / p

        cand_lex = pathlib.Path(os.path.normpath(str(cand.absolute())))
        lexical_inside = (cand_lex == out_lex or out_lex in cand_lex.parents
                          or cand_lex == out_real
                          or out_real in cand_lex.parents)
        try:
            cand_real = cand.resolve()
        except OSError:
            cand_real = cand_lex
        resolved_inside = (cand_real == out_real
                           or out_real in cand_real.parents)

        exists_reg = False
        size = 0
        mtime = 0.0
        is_exec = False
        try:
            if cand.exists() and cand_real.is_file():
                st = cand_real.stat()
                exists_reg = True
                size = int(st.st_size)
                mtime = float(st.st_mtime)
                ext = cand_real.suffix.lower()
                is_exec = bool(st.st_mode & 0o111) or ext in _EXEC_EXTS
        except OSError:
            exists_reg = False

        if not lexical_inside:
            flagged, flag_reason = True, "outside_out_dir"
        elif not resolved_inside:
            flagged, flag_reason = True, "symlink_escape"
        elif is_exec:
            flagged, flag_reason = True, "executable"
        else:
            flagged, flag_reason = False, ""

        if not exists_reg:
            item_status, reason = "missing", "not_found"
        elif size <= 0:
            item_status, reason = "missing", "empty"
        elif started_epoch > 0 and mtime < started_epoch:
            item_status, reason = "missing", "stale_mtime"
        elif fin_epoch > 0 and mtime > fin_epoch + 10.0:
            item_status, reason = "missing", "future_mtime"
        else:
            item_status, reason = "delivered", ""

        openable = (item_status == "delivered" and not flagged
                    and lexical_inside and resolved_inside and not is_exec)
        deliverables.append({
            "declared": decl_str,
            "name": p.name or decl_str,
            "path": str(cand_real if exists_reg else cand),
            "status": item_status,
            "flagged": flagged,
            "flag_reason": flag_reason,
            "openable": openable,
            "reason": reason,
        })

    if deliverables:
        delivered = (final_status == "done"
                     and all(d["status"] == "delivered" for d in deliverables))
    else:
        delivered = (final_status == "done")

    return {
        "delivered": delivered,
        "deliverables": deliverables,
        "open_actions": [d["path"] for d in deliverables if d["openable"]],
        "out_dir": str(out_dir),
    }


def build_done_notification(t: dict) -> dict:
    name = t.get("name", "task")
    status = t.get("status", "exited")
    deliverables = list(t.get("deliverables") or [])
    missing = [d.get("name") or d.get("declared", "?")
               for d in deliverables if d.get("status") != "delivered"]
    present = [d.get("name") or d.get("declared", "?")
               for d in deliverables if d.get("status") == "delivered"]
    open_actions = [d["path"] for d in deliverables if d.get("openable")]
    refused = int(t.get("refused_count") or 0)

    if missing:
        msg = f"wisp agent '{name}' claims {', '.join(missing)} — not on disk"
    elif status == "done" and present:
        msg = f"wisp agent '{name}' done — delivered {', '.join(present)}"
    else:
        answer = " ".join(str(t.get("answer") or "").split())[:300]
        tail = answer if status == "done" and answer\
            else (t.get("tail") or "")[:80]
        msg = f"wisp agent '{name}' {status}" + (f" — {tail}" if tail else "")

    if refused > 0:
        word = "command" if refused == 1 else "commands"
        msg += f" — {refused} {word} refused (mutation blocked)"

    delivered = bool(t.get("delivered",
                           status == "done" and not missing))
    return {
        "message": msg,
        "open_actions": open_actions,
        "delivered": delivered,
    }


def notify_done(t: dict, notify_fn=None) -> dict:
    info = build_done_notification(t)
                                                                            
                                                      
    rout = t.get("routine_outcome")
    if isinstance(rout, dict):
        if rout.get("ok"):
            info["notified"] = False
            return info
        if not rout.get("notify_user_once"):
            info["notified"] = False
            return info
        rid = rout.get("id") or t.get("routine_id") or t.get("name", "routine")
        info["message"] = (
            f"wisp routine '{rid}' paused after "
            f"{rout.get('consecutive_failures', 3)} consecutive failures"
        )
    if notify_fn is None:
        from .tools import system as _sys
        notify_fn = _sys.notify_tool
    notify_fn(info["message"])
    info["notified"] = True
    return info


def output(name: str, tasks_file=config.TASKS_FILE,
           log_dir=config.TASK_LOGS, max_bytes: int = 65536) -> dict:
    _reap()
    rec = _find(name, tasks_file)
    if not rec:
        return {"ok": False, "error": f"no task {name!r}", "name": name,
                "status": "", "exit_code": None, "output": ""}
    log = log_dir / f"{rec['id']}.log"
    text = ""
    try:
        with log.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            text = f.read().decode(errors="replace")
    except OSError:
        text = ""
    return {
        "ok": True,
        "name": rec["name"],
        "status": _state_of(rec),
        "exit_code": rec.get("exit_code"),
        "output": text,
    }


def artifacts(name: str, tasks_file=config.TASKS_FILE,
              log_dir=config.TASK_LOGS) -> dict:
    _reap()
    rec = _find(name, tasks_file)
    if not rec:
        return {"ok": False, "error": f"no task {name!r}", "name": name,
                "out_dir": "", "delivered": False, "deliverables": [],
                "artifacts": []}
    tid = rec.get("id") or rec["name"]
    out_dir = pathlib.Path(rec.get("out_dir") or (log_dir / tid / "out"))
    try:
        out_real = out_dir.resolve()
    except OSError:
        out_real = out_dir.absolute()
    st_now = _state_of(rec)
    dinfo = verify_deliverables(
        rec, log_dir=log_dir,
        final_status="done" if st_now == "done" else st_now)
    deliverables = rec.get("deliverables")
    if deliverables is None:
        deliverables = dinfo["deliverables"]
    delivered = rec.get("delivered")
    if delivered is None:
        delivered = dinfo["delivered"]

    files: list[dict] = []
    if out_dir.is_dir():
        for p in sorted(out_dir.rglob("*")):
            try:
                real = p.resolve()
                inside = (real == out_real or out_real in real.parents)
                if not real.is_file():
                    continue
                st = real.stat()
                is_exec = (bool(st.st_mode & 0o111)
                           or real.suffix.lower() in _EXEC_EXTS)
                files.append({
                    "name": str(p.relative_to(out_dir)),
                    "path": str(real),
                    "size": int(st.st_size),
                    "openable": bool(inside and not p.is_symlink()
                                     and not is_exec and st.st_size > 0),
                })
            except OSError:
                continue
    return {
        "ok": True,
        "name": rec["name"],
        "out_dir": str(out_dir),
        "delivered": bool(delivered),
        "deliverables": list(deliverables),
        "artifacts": files,
    }


def _elapsed(rec: dict) -> int:
    try:
        begin = datetime.fromisoformat(rec.get("resumed")
                                       or rec.get("started", ""))
    except (ValueError, TypeError):
        return 0
    return max(0, int((datetime.now(timezone.utc) - begin).total_seconds()))


def tasks(tasks_file=config.TASKS_FILE,
          log_dir=config.TASK_LOGS, recs: list | None = None) -> dict:
    _reap()
    if recs is None:
        recs = _latest(tasks_file)
    out = {}
    for rec in recs:
        if rec.get("kind") == "acp_process":
            continue
        status = _state_of(rec)
        entry = {
            "status": status,
            "task": rec.get("task", ""),
            "ts": rec.get("ts", ""),
            "tail": _tail(log_dir / f"{rec['id']}.log")
            if status == "running" else "",
        }
        if "exit_code" in rec:
            entry["exit_code"] = rec.get("exit_code")
        if "delivered" in rec:
            entry["delivered"] = rec.get("delivered")
        if "deliverables" in rec:
            entry["deliverables"] = rec.get("deliverables")
        if "out_dir" in rec:
            entry["out_dir"] = rec.get("out_dir")
        if rec.get("refused_count"):
            entry["refused_count"] = rec.get("refused_count")
        if rec.get("routine_id"):
            entry["routine_id"] = rec.get("routine_id")
        if rec.get("learned"):
            entry["learned"] = rec.get("learned")
        if "unread" in rec:
            entry["unread"] = bool(rec.get("unread"))
        if rec.get("kind") == "session" and status == "running":
                                                                  
            entry["line"] = entry["tail"]
            entry["seconds"] = _elapsed(rec)
            from . import acp_runtime
            if acp_runtime.waiting(rec):
                entry["waiting"] = True
        out[rec["name"]] = entry
    return out


def finished(prev: dict, cur: dict) -> list:
    out = []
    for name, st in cur.items():
        if prev.get(name, {}).get("status") == "running"\
                and st.get("status") != "running":
            out.append({"name": name, **st})
    return out


KILL_GRACE_S = 10.0


def _record_routine_for_task(rec: dict, final_status: str, delivered: bool,
                             routines_store=None) -> dict | None:
    rid = rec.get("routine_id")
    if not rid:
        return None
    from . import routines
    ok = (final_status == "done") and bool(delivered)
                                                                        
                     
    offline = not ok and not routines.online(None)
    outcome = routines.record_routine_outcome(rid, ok=ok, store=routines_store,
                                              offline=offline)
    return {
        "id": outcome.get("id", rid),
        "ok": bool(outcome.get("ok")),
        "unread": bool(outcome.get("unread")),
        "paused": bool(outcome.get("paused")),
        "auto_paused": bool(outcome.get("auto_paused")),
        "notify_user_once": bool(outcome.get("notify_user_once")),
        "consecutive_failures": int(outcome.get("consecutive_failures", 0)),
        "speak": False,
    }


def _tick(cfg: dict, tasks_file, log_dir, kill_grace_s: float,
          recs: list | None = None, routines_store=None) -> dict:
    _reap()
    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    if recs is None:
        recs = _latest(tasks_file)
    by_id = {r["id"]: r for r in recs if r.get("id")}
    for rec in recs:
        pid, pstart = rec.get("pid", -1), rec.get("pstart", "")
        alive = _alive(pid, pstart)
        status = rec.get("status")
        if rec.get("kind") == "session":
                                                                   
            if status == "running"\
                    and not _proc_running(by_id.get(rec.get("acp_process"))):
                _log_line({"id": rec["id"], "name": rec["name"],
                           "status": "failed", "error": "process exited",
                           "ts": stamp}, tasks_file)
            continue
        if rec.get("kind") == "acp_process":
            if status == "running" and not alive:
                _log_line({"id": rec["id"], "name": rec["name"],
                           "status": "exited", "ts": stamp}, tasks_file)
            continue
        if status == "running" and not alive:
                                                                  
            st = _proc_stat(pid) if pid > 0 else None
            pid_reused = bool(st and st[0] != "Z"
                              and pstart and st[1] != pstart)
            ec = _resolve_exit_code(rec, log_dir, pid_reused=pid_reused)
            if ec is not None:
                final_status = "done" if ec == 0 else "failed"
            else:
                final_status = "exited"
            dinfo = verify_deliverables(
                rec, finished_ts=now, log_dir=log_dir,
                final_status=final_status)
            close_rec = {
                "id": rec["id"],
                "name": rec["name"],
                "status": final_status,
                "ts": stamp,
            }
            if ec is not None:
                close_rec["exit_code"] = ec
                close_rec["delivered"] = dinfo["delivered"]
            if rec.get("delivers") or dinfo["deliverables"]:
                close_rec["delivered"] = dinfo["delivered"]
                close_rec["deliverables"] = dinfo["deliverables"]
                close_rec["open_actions"] = dinfo["open_actions"]
            if rec.get("routine_id") and not rec.get("routine_recorded"):
                rout = _record_routine_for_task(
                    rec, final_status, dinfo["delivered"],
                    routines_store=routines_store)
                if rout is not None:
                    close_rec["routine_id"] = rec["routine_id"]
                    close_rec["routine_recorded"] = True
                    close_rec["routine_outcome"] = rout
                    close_rec["unread"] = rout["unread"]
            close_rec["learned"] = learned_for(rec, log_dir, final_status)
            _log_line(close_rec, tasks_file)
        elif (status in ("cancelled", "timed_out") and not alive
              and rec.get("routine_id") and not rec.get("routine_recorded")):
                                                                       
                                                                    
            rout = _record_routine_for_task(
                rec, status, False, routines_store=routines_store)
            if rout is not None:
                _log_line({
                    "id": rec["id"], "name": rec["name"],
                    "routine_id": rec["routine_id"],
                    "routine_recorded": True,
                    "routine_outcome": rout,
                    "unread": rout["unread"],
                    "ts": stamp,
                }, tasks_file)
        elif status in ("cancelled", "timed_out") and alive:
                                                                     
                                                        
            try:
                since = (now - datetime.fromisoformat(
                    rec.get("ts", ""))).total_seconds()
            except (ValueError, TypeError):
                since = kill_grace_s
            if since >= kill_grace_s:
                _signal(rec, signal.SIGKILL)
    _reap_expired(cfg, tasks_file, recs=recs)
                                                                    
    return tasks(tasks_file, log_dir)


def _tick_events(cfg, tasks_file, log_dir, kill_grace_s,
                 routines_store=None) -> tuple:
    recs = _latest(tasks_file)
    by_id = {r["id"]: r for r in recs if r.get("id")}
                                                                        
                                                      
    was_running = {r["name"] for r in recs
                   if r.get("status") == "running"
                   and (r.get("kind") != "session"
                        or not _proc_running(by_id.get(r.get("acp_process"))))}
    cur = _tick(cfg, tasks_file, log_dir, kill_grace_s, recs=recs,
                routines_store=routines_store)
                                                                       
                                                        
    done = []
    for n in cur:
        if n in was_running and cur[n]["status"] != "running":
            done.append(finished_entry(n, cur[n], _find(n, tasks_file),
                                       log_dir))
    return cur, done


_FINISH_KEYS = ("exit_code", "delivered", "deliverables", "open_actions",
                "out_dir", "refused_count", "routine_id", "routine_outcome",
                "unread", "answer", "stop_reason")
_EVENT_KEYS = ("exit_code", "delivered", "deliverables", "open_actions",
               "refused_count", "routine_id")


def finished_entry(name: str, cur: dict, rec: dict | None,
                   log_dir=config.TASK_LOGS) -> dict:
    entry = {"name": name, **cur}
    if rec is not None:
        if not entry["tail"]:
            entry["tail"] = _tail(log_dir / f"{rec['id']}.log")
        for k in _FINISH_KEYS:
            if k in rec and k not in entry:
                entry[k] = rec[k]
    return entry


def emit_finished(bus, t: dict, on_finished=None) -> None:
    ev_kw = {"name": t["name"], "status": t["status"], "tail": t["tail"]}
    for k in _EVENT_KEYS:
        if k in t:
            ev_kw[k] = t[k]
    bus.emit_event("task_finished", **ev_kw)
    if on_finished:
        on_finished(t)


def _kill_scope(scope: str, sig: int) -> None:
    if not scope or not shutil.which("systemctl"):
        return
    try:
        subprocess.run(["systemctl", "--user", "kill",
                        f"--signal={signal.Signals(sig).name}", scope],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def sweep_orphans(tasks_file=config.TASKS_FILE,
                  kill_grace_s: float = KILL_GRACE_S) -> list:
    recs = _latest(tasks_file)
    procs = [r for r in recs if r.get("kind") == "acp_process"
             and r.get("status") == "running"]
    live = [r for r in procs if r.get("pstart")
            and _alive(r.get("pid", -1), r["pstart"])]
    for r in live:
        _kill_scope(r.get("scope", ""), signal.SIGTERM)
        _signal(r, signal.SIGTERM)
    deadline = time.monotonic() + kill_grace_s
    while live and time.monotonic() < deadline:
        live = [r for r in live if _alive(r["pid"], r["pstart"])]
        if live:
            time.sleep(0.05)
    for r in live:
        _kill_scope(r.get("scope", ""), signal.SIGKILL)
        _signal(r, signal.SIGKILL)
    stamp = datetime.now(timezone.utc).isoformat()
    ids = {r["id"] for r in procs}
    swept = []
    for r in recs:
        if r.get("kind") == "session" and r.get("status") == "running"\
                and r.get("acp_process") in ids:
            _log_line({"id": r["id"], "name": r["name"],
                       "status": "interrupted", "ts": stamp}, tasks_file)
            swept.append(r["name"])
    for r in procs:
        _log_line({"id": r["id"], "name": r["name"], "status": "exited",
                   "ts": stamp}, tasks_file)
    return swept


def reconcile_routines(cfg: dict, tasks_file=config.TASKS_FILE,
                       log_dir=config.TASK_LOGS, routines_store=None,
                       on_finished=None) -> list:
    _, done = _tick_events(cfg, tasks_file, log_dir, KILL_GRACE_S,
                           routines_store=routines_store)
    seen = {t["name"] for t in done}
    for rec in _latest(tasks_file):
        if (rec.get("routine_id") and not rec.get("routine_recorded")
                and _state_of(rec) != "running"
                and rec.get("name") not in seen):
            st_now = _state_of(rec)
            delivered = bool(rec.get("delivered", st_now == "done"))
            rout = _record_routine_for_task(
                rec, st_now, delivered, routines_store=routines_store)
            if rout is not None:
                _log_line({
                    "id": rec["id"],
                    "name": rec["name"],
                    "routine_id": rec["routine_id"],
                    "routine_recorded": True,
                    "routine_outcome": rout,
                    "unread": rout["unread"],
                }, tasks_file)
                entry = {
                    "name": rec["name"],
                    "status": st_now,
                    "tail": _tail(log_dir / f"{rec['id']}.log"),
                    "routine_id": rec["routine_id"],
                    "routine_outcome": rout,
                    "unread": rout["unread"],
                }
                done.append(entry)
    if on_finished:
        for t in done:
            on_finished(t)
    return done


def start_reaper(cfg: dict, bus, stop: threading.Event,
                 interval_s: float = 5.0, tasks_file=config.TASKS_FILE,
                 log_dir=config.TASK_LOGS, on_finished=None,
                 kill_grace_s: float = KILL_GRACE_S) -> threading.Thread:
    def run() -> None:
        from . import acp_runtime
        try:
                                                                        
                                                                  
            if acp_runtime.manager() is None:
                sweep_orphans(tasks_file, kill_grace_s)
        except Exception:
            pass
        while not stop.is_set():
            try:
                cur, done = _tick_events(cfg, tasks_file, log_dir,
                                         kill_grace_s)
                bus.publish(None, tasks=cur)
                for t in done:
                    emit_finished(bus, t, on_finished)
            except Exception:
                pass                                           
            stop.wait(interval_s)
    th = threading.Thread(target=run, name="agent-reaper", daemon=True)
    th.start()
    return th
