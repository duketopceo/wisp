"""Turn runner for the replay harness (backend U14).

``run_turn(fixture)`` starts the fake model servers on loopback
ephemeral ports, then runs the REAL ``wisp.pipeline.run_listen`` for one
turn in a child process whose HOME and XDG dirs are a temp tree, with a
fixture WAV standing in for the recorder. It returns the observed state
events, trace events and timing spans. Nothing is written to the real
state/config dirs and the live wispd daemon is never contacted.

Why a child process rather than in-process: ``wisp.config``/``session``/
``trace`` bind their paths at import time, so isolating them reliably
means setting the environment before the first import. The child also
installs the loopback-only ``NetworkGuard`` below.

Events come from a ``StateBus`` subscription in the child (U2): every
write once, in ``seq`` order, with the diff applied onto the subscribe
snapshot. The child also audits that nothing but the bus wrote
``state.json`` (``TurnResult.bus``). The runner never writes state.

Shell note: the child's HOME is an empty temp dir and PATH is only the
fake bin dir, but ``wisp.safe_shell`` resolves its programs from
/usr/bin and /bin directly (never PATH). So a safe ``ls ~`` or
``touch ~/note.txt`` really runs, by design, inside the temp HOME.
"""
import ipaddress
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "turns"

sys.path.insert(0, str(HERE.parent))
import shorttmp  # noqa: E402
from harness import fakes  # noqa: E402
from fakes import FakeSet  # noqa: E402  (W5: cua/hypr/notify/systemctl)

# Shared CI runners (esp. macOS) add 10-150ms of scheduler jitter per
# wall-clock measurement; scale latency bounds there while keeping the
# tight spec bound locally.
JITTER = 2.0 if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS") \
    else 1.0


class NetworkViolation(OSError):
    """Raised when code under test tries to leave loopback."""


class NetworkGuard:
    """Fail-closed socket guard: only loopback TCP/UDP and AF_UNIX are
    allowed. Every refused attempt is recorded in ``violations``."""

    def __init__(self):
        self.violations: list = []
        self._saved: dict = {}

    @staticmethod
    def _host_ok(host) -> bool:
        if isinstance(host, bytes):
            host = host.decode(errors="replace")
        if host in (None, "", "localhost"):
            return True
        try:
            return ipaddress.ip_address(host.split("%")[0]).is_loopback
        except ValueError:
            return False

    def _check(self, what: str, host) -> None:
        if not self._host_ok(host):
            self.violations.append(f"{what} {host}")
            raise NetworkViolation(
                f"replay harness blocked non-loopback {what}: {host}")

    def install(self) -> None:
        guard = self
        orig_connect = socket.socket.connect
        orig_connect_ex = socket.socket.connect_ex
        orig_gai = socket.getaddrinfo
        orig_ghbn = socket.gethostbyname
        self._saved = {"connect": orig_connect,
                       "connect_ex": orig_connect_ex,
                       "getaddrinfo": orig_gai,
                       "gethostbyname": orig_ghbn}

        af_unix = getattr(socket, "AF_UNIX", None)  # absent on Windows

        def connect(sock, address):
            if af_unix is None or sock.family != af_unix:
                guard._check("connect", address[0])
            return orig_connect(sock, address)

        def connect_ex(sock, address):
            if af_unix is None or sock.family != af_unix:
                guard._check("connect", address[0])
            return orig_connect_ex(sock, address)

        def getaddrinfo(host, *a, **kw):
            guard._check("resolve", host)
            return orig_gai(host, *a, **kw)

        def gethostbyname(host):
            guard._check("resolve", host)
            return orig_ghbn(host)

        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex
        socket.getaddrinfo = getaddrinfo
        socket.gethostbyname = gethostbyname

    def uninstall(self) -> None:
        if not self._saved:
            return
        socket.socket.connect = self._saved["connect"]
        socket.socket.connect_ex = self._saved["connect_ex"]
        socket.getaddrinfo = self._saved["getaddrinfo"]
        socket.gethostbyname = self._saved["gethostbyname"]
        self._saved = {}


# -- fixtures ------------------------------------------------------

def resolve_fixture_path(path) -> pathlib.Path:
    """Absolute path of a fixture: as given (relative to the CWD), else a
    short name under tests/fixtures/turns (``.json`` optional)."""
    p = pathlib.Path(path)
    for cand in (p, p.with_suffix(p.suffix + ".json") if not p.suffix
                 else p):
        if cand.exists():
            return cand.resolve()
    if not p.is_absolute():
        for cand in (FIXTURE_DIR / p, FIXTURE_DIR / (str(p) + ".json")):
            if cand.exists():
                return cand.resolve()
    raise FileNotFoundError(f"replay fixture not found: {path}")


def load_fixtures(path) -> list:
    """All fixtures in a ``.json`` file (one) or ``.jsonl`` (one per
    non-blank line). Every fixture records its resolved directory in
    ``_dir``; relative ``audio`` is resolved against it at run time, so
    the CWD never matters."""
    p = resolve_fixture_path(path)
    text = p.read_text()
    rows = ([json.loads(ln) for ln in text.splitlines() if ln.strip()]
            if p.suffix == ".jsonl" else [json.loads(text)])
    for fx in rows:
        fx["_dir"] = str(p.parent)
    return rows


def load_fixture(path) -> dict:
    return load_fixtures(path)[0]


def resolve_audio(fx: dict) -> pathlib.Path:
    """Fixture WAV as an absolute path (fixture-relative unless already
    absolute). Raises FileNotFoundError up front, not in the child."""
    base = pathlib.Path(fx.get("_dir", FIXTURE_DIR)).resolve()
    wav = pathlib.Path(fx["audio"])
    wav = wav if wav.is_absolute() else base / wav
    if not wav.is_file():
        raise FileNotFoundError(
            f"fixture audio not found: {wav} (audio={fx['audio']!r})")
    return wav.resolve()


def dedupe(seq: list) -> list:
    out: list = []
    for s in seq:
        if not out or out[-1] != s:
            out.append(s)
    return out


@dataclass
class TurnResult:
    fixture: str = ""
    exit_code: int = 0
    stderr: str = ""
    events: list = field(default_factory=list)   # state transitions
    trace: list = field(default_factory=list)    # wisp trace events
    bus: dict = field(default_factory=dict)      # StateBus writer audit (U2)
    final: dict = field(default_factory=dict)    # last snapshot
    calls: dict = field(default_factory=dict)    # fake name -> [call]
    spans: dict = field(default_factory=dict)    # ms timings
    violations: list = field(default_factory=list)
    launch_calls: list = field(default_factory=list)
    media_calls: list = field(default_factory=list)
    notifications: list = field(default_factory=list)
    fake_calls: dict = field(default_factory=dict)  # cua/hypr/notify/...
    interrupt_fired: bool = False
    interrupt_t_ms: int = 0
    peer_closed: dict = field(default_factory=dict)  # fake -> bool
    tempdir: str = ""
    endpoint_urls: dict = field(default_factory=dict)
    expect: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)    # rel path -> text (collect)
    second_start: dict = field(default_factory=dict)  # B29: rc/stderr/pid

    @property
    def statuses(self) -> list:
        return dedupe([e["status"] for e in self.events])

    def chat_calls(self, name: str = "brain") -> list:
        """Completion requests only (reachability probes excluded)."""
        return [c for c in self.calls.get(name, [])
                if c["path"].rstrip("/").endswith("/chat/completions")]

    def trace_events(self, step: str) -> list:
        return [dict(e.get("data", {}), ms=e.get("ms"))
                for e in self.trace if e.get("step") == step]

    def timeline(self) -> list:
        """(t_ms, label) rows merging state events, fake-server calls
        and trace spans, sorted by time — for replay_turn.py."""
        rows = []
        for e in self.events:
            rows.append((e["t_ms"], f"state  {e['status']}"
                         + (f"  answer={e['answer']!r}"
                            if e.get("answer") else "")))
        for name, calls in self.calls.items():
            for c in calls:
                rows.append((c["t_ms"], f"fake   {name} "
                             f"{c['method']} {c['path']}"))
        return sorted(rows, key=lambda r: r[0])


def stop_ms(res: "TurnResult"):
    """Interrupt fired -> first terminal state event (P9), or None."""
    if not res.interrupt_fired:
        return None
    after = [e["t_ms"] for e in res.events
             if e["status"] in ("idle", "done", "error")
             and e["t_ms"] >= res.interrupt_t_ms]
    return after[0] - res.interrupt_t_ms if after else None


def check_expectations(res: TurnResult) -> list:
    """Compare a result with the fixture's ``expect`` block; returns a
    list of human-readable mismatches (empty = pass)."""
    ex, bad = res.expect, []

    def want(key, got):
        if key in ex and ex[key] != got:
            bad.append(f"{key}: expected {ex[key]!r}, got {got!r}")

    want("statuses", res.statuses)
    if "error_detail_contains" in ex and ex["error_detail_contains"] \
            not in str(res.final.get("error_detail", "")):
        bad.append(f"error_detail_contains {ex['error_detail_contains']!r}"
                   f" not in {res.final.get('error_detail')!r}")
    want("answer", res.final.get("answer"))
    want("transcript", res.final.get("transcript"))
    want("launch_calls", res.launch_calls)
    want("media_calls", res.media_calls)
    want("error_code", res.final.get("error_code"))
    if "brain_fallback_from" in ex:
        got = [e.get("fallback_from")
               for e in res.trace_events("brain_call")]
        want_ = ex["brain_fallback_from"]
        if got != [want_]:
            bad.append(f"brain_fallback_from: expected {[want_]!r}, "
                       f"got {got!r}")
    if "peer_closed" in ex:
        for name in ex["peer_closed"]:
            if not res.peer_closed.get(name):
                bad.append(f"peer_closed: {name} never saw the client "
                           "hang up")
    if "cua_calls" in ex:
        want("cua_calls", [c["tool"] for c in
                           res.fake_calls.get("cua", [])])
    if "notify_bodies" in ex:
        want("notify_bodies", [n["body"] for n in
                               res.fake_calls.get("notify", [])])
    if "notify_count" in ex:
        want("notify_count", len(res.fake_calls.get("notify", [])))
    if "systemctl_calls" in ex:
        want("systemctl_calls", res.fake_calls.get("systemctl", []))
    for sub in ex.get("hypr_requests_contain", []):
        if not any(sub in r for r in res.fake_calls.get("hypr", [])):
            bad.append(f"hypr_requests_contain: {sub!r} never requested")
    if "groq_tts_calls" in ex:
        want("groq_tts_calls", len(res.calls.get("groq_tts", [])))
    if "jev_calls" in ex:
        want("jev_calls", len(res.calls.get("jev", [])))
    elif res.calls.get("jev"):
        # the Jev router is retired: a turn that reaches the endpoint
        # without declaring it is a stray hop, not an expectation
        bad.append(f"jev_calls: {len(res.calls['jev'])} undeclared request(s) "
                   "to the Jev fake (declare expect.jev_calls for a fixture "
                   "that exercises Jev, including grounding)")
    if "steps_contain" in ex:
        steps = res.final.get("steps", [])
        if len(steps) != len(ex["steps_contain"]):
            bad.append(f"steps_contain: expected {len(ex['steps_contain'])}"
                       f" steps, got {steps!r}")
        else:
            for want_s, got_s in zip(ex["steps_contain"], steps):
                if want_s not in got_s:
                    bad.append(f"steps_contain: {want_s!r} not in {got_s!r}")
    if "stop_within_ms" in ex:
        ms = stop_ms(res)
        bound = ex["stop_within_ms"] * JITTER
        if ms is None or ms > bound:
            bad.append(f"stop_within_ms: expected <= "
                       f"{ex['stop_within_ms']} ({bound:g} w/ jitter), "
                       f"got {ms}")
    if "points_growth" in ex or "points_gap_ms_min" in ex:
        # point counts while speaking (empty lists skipped): the list
        # grows with the sentences, never jumping ahead of them
        seen = [(len(e["points"]), e["t_ms"]) for e in res.events
                if e["status"] == "speaking" and e.get("points")]
        want("points_growth", dedupe([n for n, _ in seen]))
        if "points_gap_ms_min" in ex:
            t = {}
            for n, ms in seen:
                t.setdefault(n, ms)
            gap = t[2] - t[1] if 1 in t and 2 in t else None
            if gap is None or gap < ex["points_gap_ms_min"]:
                bad.append(f"points_gap_ms_min: expected >= "
                           f"{ex['points_gap_ms_min']} between the first "
                           f"1-point and 2-point events, got {gap}")
    if "drawings_growth" in ex or "drawings_gap_ms_min" in ex:
        # drawing counts while speaking (empty lists skipped), like points
        seen = [(len(e["drawings"]), e["t_ms"]) for e in res.events
                if e["status"] == "speaking" and e.get("drawings")]
        want("drawings_growth", dedupe([n for n, _ in seen]))
        if "drawings_gap_ms_min" in ex:
            t = {}
            for n, ms in seen:
                t.setdefault(n, ms)
            gap = t[2] - t[1] if 1 in t and 2 in t else None
            if gap is None or gap < ex["drawings_gap_ms_min"]:
                bad.append(f"drawings_gap_ms_min: expected >= "
                           f"{ex['drawings_gap_ms_min']} between the first "
                           f"1-drawing and 2-drawing events, got {gap}")
    if ex.get("tag_free"):
        # no tag in any published answer, and everything clears at done
        for e in res.events:
            if "[" in str(e.get("answer", "")):
                bad.append(f"tag_free: tag in answer {e['answer']!r}")
                break
        last = res.events[-1] if res.events else {}
        if last.get("status") == "done" and (last.get("drawings")
                                             or last.get("points")):
            bad.append("tag_free: points/drawings not cleared at done")
    want("tool_calls", [t["name"] for t in res.trace_events("tool_call")])
    reqs = [json.dumps(c["body"], ensure_ascii=False)
            for c in res.chat_calls()]
    for key, present in (("brain_request_contains", True),
                         ("brain_request_lacks", False)):
        for i, sub in ex.get(key, []):
            if i >= len(reqs):
                bad.append(f"{key}: no brain request #{i} "
                           f"({len(reqs)} made)")
            else:
                # the body is JSON-serialized, so match the escaped form
                # of the substring too (quotes, newlines)
                hit = sub in reqs[i] or json.dumps(
                    sub, ensure_ascii=False)[1:-1] in reqs[i]
                if hit != present:
                    bad.append(f"{key}: {sub!r} "
                               f"{'missing from' if present else 'found in'}"
                               f" brain request #{i}")
    if "ydotool_calls" in ex:
        want("ydotool_calls", res.fake_calls.get("ydotool", []))
    if "brain_calls" in ex:
        want("brain_calls", len(res.chat_calls()))
    if "result_prefix" in ex and not str(
            res.final.get("result", "")).startswith(ex["result_prefix"]):
        bad.append(f"result_prefix {ex['result_prefix']!r} not in "
                   f"{res.final.get('result')!r}")
    if "error_contains" in ex and ex["error_contains"] not in str(
            res.final.get("error", "")):
        bad.append(f"error_contains {ex['error_contains']!r} not in "
                   f"{res.final.get('error')!r}")
    return bad


# -- running -------------------------------------------------------

def _build_fakes(fx: dict) -> dict:
    eps = fx.get("endpoints", {})
    live = {}
    for name in ("jev", "brain", "whisper"):
        live[name] = fakes.KINDS[name](dict(eps.get(name, {})))
    for name in ("brain2", "uitars", "groq_tts"):
        if name in eps:
            live[name] = fakes.KINDS[name](dict(eps[name]))
    return live


def child_env(tmp: pathlib.Path, fs: FakeSet, extra: dict | None = None) -> dict:
    """The turn child's environment. PATH is ONLY the fake bin dir, so a
    real binary (cua-driver, hyprctl, notify-send, systemctl, ...) can
    never be reached: whatever is not faked is "command not found"."""
    env = {
        "PATH": "",
        "HOME": str(tmp / "home"),
        "XDG_CONFIG_HOME": str(tmp / "config"),
        "XDG_DATA_HOME": str(tmp / "data"),
        "XDG_STATE_HOME": str(tmp / "state"),
        "XDG_RUNTIME_DIR": str(tmp / "run"),
        "TMPDIR": str(tmp),
        "WISP_OS": "linux",
        "WISP_FAKE_STT_KEY": "fake-stt-key",
        "OPENROUTER_API_KEY": "fake-openrouter-key",
        "GROQ_API_KEY": "fake-groq-key",
        "PYTHONPATH": str(ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if os.name == "nt":
        # Winsock init and home resolution die without these
        # (WinError 10106); PATH still stays fake-bin-only.
        for k in ("SystemRoot", "WINDIR", "COMSPEC", "APPDATA",
                  "LOCALAPPDATA", "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH",
                  "PATHEXT"):
            v = os.environ.get(k)
            if v is not None:
                env[k] = v
        env["USERPROFILE"] = str(tmp / "home")
    env.update(fs.env())
    env.update(extra or {})
    return env


def run_turn(fixture, timeout: float = 60.0,
             collect_files: bool = False) -> TurnResult:
    fx = fixture if isinstance(fixture, dict) else load_fixture(fixture)
    wav = resolve_audio(fx)
    tmp = pathlib.Path(shorttmp.mkdtemp(prefix="wr-"))
    live = {}
    fs = None
    try:
        fs = FakeSet(fx.get("fakes", {}), tmp, tmp / "home", tmp / "run")
    except ValueError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    live = _build_fakes(fx)
    res = TurnResult(fixture=fx.get("name", ""), tempdir=str(tmp),
                     expect=fx.get("expect", {}))
    try:
        fs.start()
        for s in live.values():
            s.start()
        res.endpoint_urls = {k: s.url for k, s in live.items()}
        urls = dict(res.endpoint_urls)
        if fx.get("brain_base_url_override"):
            urls["brain_base"] = fx["brain_base_url_override"]
        else:
            urls["brain_base"] = urls["brain"] + "/v1"
        if "brain2" in urls:
            urls["brain2_base"] = urls["brain2"] + "/v1"
        spec = {
            "tmp": str(tmp),
            "wav": str(wav),
            "real_notify": "notify" in fx.get("fakes", {}),
            "real_hypr": "hypr" in fx.get("fakes", {}),
            "urls": urls,
            "config": fx.get("config", {}),
            "catalog": fx.get("catalog"),
            "launch_results": fx.get("launch_results"),
            "tab_results": fx.get("tab_results"),
            "media_results": fx.get("media_results"),
            "chooser": fx.get("chooser"),
            "notify_now": fx.get("notify_now"),
            "selection": fx.get("selection"),
            "window_text": fx.get("window_text"),
            "interrupt_after_ms": fx.get("interrupt_after_ms"),
            "interrupt_after_first_delta_ms":
                fx.get("interrupt_after_first_delta_ms"),
            "interrupt_after_in_flight_ms":
                fx.get("interrupt_after_in_flight_ms"),
            "interrupt_after_step_done_ms":
                fx.get("interrupt_after_step_done_ms"),
            "second_start": bool(fx.get("second_start")),
            "result": str(tmp / "result.json"),
        }
        spec_path = tmp / "spec.json"
        spec_path.write_text(json.dumps(spec))
        home = tmp / "home"
        home.mkdir(exist_ok=True)
        env = child_env(tmp, fs, fx.get("env"))
        proc = subprocess.run(
            [sys.executable, str(HERE / "_child.py"), str(spec_path)],
            env=env, capture_output=True, text=True, timeout=timeout,
            cwd=str(tmp))
        res.exit_code, res.stderr = proc.returncode, proc.stderr
        out = {}
        rp = pathlib.Path(spec["result"])
        if rp.exists():
            out = json.loads(rp.read_text())
        res.events = out.get("events", [])
        res.trace = out.get("trace", [])
        res.bus = out.get("bus", {})
        res.final = out.get("final", {})
        res.second_start = out.get("second_start", {})
        res.violations = out.get("violations", []) + fs.violations()
        res.fake_calls = fs.calls()
        res.launch_calls = out.get("launch_calls", [])
        res.media_calls = out.get("media_calls", [])
        res.notifications = out.get("notifications", [])
        res.interrupt_fired = out.get("interrupt_fired", False)
        res.interrupt_t_ms = round((out.get("interrupt_t", 0) - out.get("t0", 0)) * 1000)
        t0 = out.get("t0", 0.0)
        for e in res.events:
            e["t_ms"] = round((e["t"] - t0) * 1000)
        res.calls = {}
        for name, s in live.items():
            res.calls[name] = [
                {"path": c["path"], "method": c["method"],
                 "body": c["body"], "t": c["t"],
                 "t_ms": round((c["t"] - t0) * 1000)}
                for c in s.calls]
        res.peer_closed = {n: s.peer_closed for n, s in live.items()}
        res.spans = _spans(res)
        if collect_files:
            res.files = _collect(tmp)
        return res
    finally:
        for s in live.values():
            s.stop()
        fs.stop()
        shutil.rmtree(tmp, ignore_errors=True)


def _collect(tmp: pathlib.Path) -> dict:
    """Every file the turn left under the temp HOME / XDG tree (text, rel
    path keys), for tests that audit what a turn wrote to disk."""
    out = {}
    for sub in ("home", "config", "data", "state", "run"):
        base = tmp / sub
        for p in sorted(base.rglob("*")) if base.is_dir() else []:
            if p.is_file() and not p.is_symlink():
                out[f"{sub}/{p.relative_to(base)}"] = p.read_text(
                    errors="replace")
    return out


def _spans(res: TurnResult) -> dict:
    """Timing spans derived from observed events (ms).

    first_token_ms: brain chat request arriving at the fake -> first
    state event carrying streamed answer text. U1 adds a first-class
    ``first_token`` trace span; this one is measured from outside so it
    is independent of it.
    """
    spans = {}
    brain = res.chat_calls()
    if brain:
        t_req = brain[0]["t"]
        for e in res.events:
            if e["status"] == "speaking" and e.get("answer"):
                spans["first_token_ms"] = round((e["t"] - t_req) * 1000)
                break
    if res.events:
        spans["turn_ms"] = res.events[-1]["t_ms"] - res.events[0]["t_ms"]
    return spans
