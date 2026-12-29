import json
import secrets
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config, proof_core

TRACE_FILE = config.DATA_DIR / "trace.jsonl"
_MAX_MB = 10                                                      
_DATA_BYTES = 8192                             
_enabled = None                              


def _cfg_flag() -> bool:
    global _enabled
    from . import devsession
    if devsession.is_on():                                           
        return True                                                    
    if _enabled is None:
        v = config.load_config().get("debug", {}).get("trace", "true")
        _enabled = str(v).lower() not in ("false", "0", "no", "off")
    return _enabled


def reset_cache() -> None:
    global _enabled
    _enabled = None


_local = threading.local()


def new_turn() -> str:
    turn = f"t{secrets.token_hex(4)}"
    _local.turn = turn
    return turn


def set_turn(turn: str) -> None:
    _local.turn = turn


def current() -> str:
    return getattr(_local, "turn", "sys")


def _clip(obj):
    if isinstance(obj, str):
        return obj if len(obj.encode()) <= _DATA_BYTES\
            else obj.encode()[:_DATA_BYTES].decode(errors="replace") + "…"
    if isinstance(obj, dict):
        return {k: _clip(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clip(v) for v in obj]
    return obj


def _rotate(path) -> None:
    try:
        if path.stat().st_size > _MAX_MB * 1024 * 1024:
            prev = path.with_suffix(".1.jsonl")
            try:
                prev.unlink()
            except FileNotFoundError:
                pass
            path.rename(prev)
    except OSError:
        pass


_ACTIVE: dict = {}


def _write_core(turn: str, step: str, kind: str, data: dict,
                ms: int | None, snapshot_id: str | None) -> bool:
    """Write one trace record from the Rust core. False asks for fallback."""
    binary = proof_core.core_binary()
    if binary is None:
        return False
    payload = {"turn": turn, "step": step, "kind": kind,
               "data": _clip(data), "ms": ms}
    if snapshot_id:
        payload["snapshot_id"] = snapshot_id
    try:
        code, _, _ = proof_core.run_core(
            binary, ["trace", "emit", "--path", str(TRACE_FILE)],
            json.dumps(payload, separators=(",", ":")), 5)
    except (proof_core.ProofCoreError, ValueError):
        return False
    return code == 0


def _write_python(turn: str, step: str, kind: str, data: dict,
                  ms: int | None, snapshot_id: str | None) -> None:
    ev = {"ts": datetime.now(timezone.utc).isoformat(), "turn": turn,
          "step": step, "kind": kind, "ms": ms, "data": _clip(data)}
    if snapshot_id:
        ev["snapshot_id"] = snapshot_id
    from . import private
    TRACE_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _rotate(TRACE_FILE)
    with private.open_append(TRACE_FILE) as f:
        f.write(json.dumps(ev, separators=(",", ":")) + "\n")


def emit(turn: str, step: str, kind: str,
         data: dict | None = None, ms: int | None = None,
         snapshot_id: str | None = None) -> None:
    if kind == "tool" and step == "tool_call":
        sp = _ACTIVE.get(turn)
        if sp is not None:
            sp.fire("first_step")
    if not _cfg_flag():
        return
    data = data or {}
    if _write_core(turn, step, kind, data, ms, snapshot_id):
        return
    try:
        _write_python(turn, step, kind, data, ms, snapshot_id)
    except OSError:
        pass


_T0_MAX_AGE_NS = 10_000_000_000                                        
_T0_MAX_SKEW_NS = 50_000_000                                              


class Spans:

    def __init__(self, t0_ns=None, clock=time.monotonic_ns,
                 wall=time.time_ns):
        self._clock = clock
        self._wall = wall
        self.t0, self.t0_source = self._resolve(t0_ns)
        self.rel0, self.rel0_source = self.t0, self.t0_source
        self.turn = None
        self.ms = {}
        self._end = {}
        self._pending = []
        self._armed = {}
        self._once = set()
        self._lock = threading.Lock()

    def _resolve(self, t0_ns):
        now = self._clock()
        if isinstance(t0_ns, int) and not isinstance(t0_ns, bool)\
                and t0_ns > 0:
            age = self._wall() - t0_ns
            if -_T0_MAX_SKEW_NS <= age <= _T0_MAX_AGE_NS:
                return now - max(age, 0), "client"
        return now, "daemon"

    def now(self) -> int:
        return self._clock()

    def set_release(self, t0_ns=None) -> None:
        self.rel0, self.rel0_source = self._resolve(t0_ns)

    def adopt_release(self, other: "Spans") -> None:
        self.rel0, self.rel0_source = other.t0, other.t0_source

    def mark_ns(self, name: str) -> int:
        return self._end[name]

    def record(self, name: str, start_ns: int, **data) -> int:
        end = self._clock()
        ms = round((end - start_ns) / 1e6)
        with self._lock:
            self.ms[name] = ms
            self._end[name] = end
            ev = (name, ms, dict(
                data, offset_ms=round((end - self.t0) / 1e6),
                t0_source=self.t0_source))
            if self.turn is None:
                self._pending.append(ev)
                return ms
        emit(self.turn, ev[0], "span", ev[2], ms=ev[1])
        return ms

    def record_once(self, name: str, start_ns: int, **data) -> bool:
        with self._lock:
            if name in self.ms or name in self._once:
                return False
            self._once.add(name)
        self.record(name, start_ns, **data)
        return True

    @contextmanager
    def timed(self, name: str, **data):
        start = self._clock()
        try:
            yield
        finally:
            self.record(name, start, **data)

    def bind(self, turn: str) -> None:
        with self._lock:
            self.turn = turn
            pending, self._pending = self._pending, []
        _ACTIVE[turn] = self
        for name, ms, data in pending:
            emit(turn, name, "span", data, ms=ms)

    def close(self) -> None:
        if self.turn:
            _ACTIVE.pop(self.turn, None)

    def arm(self, name: str, start_ns=None) -> None:
        self._armed[name] = start_ns if start_ns is not None\
            else self._clock()

    def fire(self, name: str) -> None:
        start = self._armed.pop(name, None)
        if start is not None:
            self.record(name, start)

    def legacy_timing(self) -> dict:
        m = self.ms
        out = {"record_ms": m.get("record", 0)}
        if "stt" in m:
            out["stt_ms"] = m["stt"]
        if "context" in m or "route" in m:
            out["jev_ms"] = m.get("context", 0) + m.get("route", 0)
        if "done" in m:
            out["act_ms"] = m["done"]
        return out


def stream_spans(headers_ms, first_token_ms, total_ms, tokens: int,
                 turn: str = "", **data) -> None:
    turn = turn or current()
    if isinstance(headers_ms, int):
        emit(turn, "headers_at", "span", dict(data), ms=headers_ms)
    if isinstance(first_token_ms, int):
        emit(turn, "first_token_at", "span", dict(data), ms=first_token_ms)
        gen = max(0, int(total_ms) - first_token_ms)
        d = dict(data, count=int(tokens))
        if gen > 0:
            d["tps"] = round(int(tokens) * 1000 / gen, 1)
        emit(turn, "tokens", "span", d, ms=gen)


FIRST_VOICE = "first_voice"
FIRST_VOICE_STAGES = ("stt", "context", "route", "first_token")
FIRST_VOICE_REST = "speech"


def first_voice(ms: dict):
    total = ms.get(FIRST_VOICE)
    if not isinstance(total, (int, float)) or isinstance(total, bool):
        return None
    stages = [{"name": n, "ms": ms[n]} for n in FIRST_VOICE_STAGES
              if isinstance(ms.get(n), (int, float))]
    rest = total - sum(s["ms"] for s in stages)
    stages.append({"name": FIRST_VOICE_REST, "ms": max(0, rest)})
    return {"total": max(total, sum(s["ms"] for s in stages)),
            "stages": stages}


def read(path=None, tail: int = 50, turn: str = "",
         kind: str = "") -> list:
    path = path or TRACE_FILE
    events = []
    try:
        for line in path.read_text().splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict) or "turn" not in ev\
                    or "step" not in ev:
                continue                                    
            if turn and ev.get("turn") != turn:
                continue
            if kind and ev.get("kind") != kind:
                continue
            events.append(ev)
    except OSError:
        return []
    return events[-tail:]


def main(argv: list) -> int:
    tail, turn, kind = 50, "", ""
    latency, since = False, "24h"
    it = iter(argv)
    for a in it:
        if a == "--latency":
            latency = True
        elif a == "--since":
            since = next(it, "24h")
        elif a == "--tail":
            tail = int(next(it, "50"))
        elif a == "--turn":
            turn = next(it, "")
        elif a == "--kind":
            kind = next(it, "")
    if latency:
        from . import telemetry
        print(telemetry.latency_text(telemetry.parse_since(since)))
        return 0
    for ev in read(tail=tail, turn=turn, kind=kind):
        ms = f" {ev['ms']}ms" if ev.get("ms") is not None else ""
        data = json.dumps(ev.get("data", {}), ensure_ascii=False)
        print(f"{ev['ts'][11:19]} {ev['turn']} {ev['kind']}/"
              f"{ev['step']}{ms} {data[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
