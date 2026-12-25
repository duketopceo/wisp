import collections
import json
import os
import threading
import time
from datetime import datetime, timezone

from . import config
from . import status as _status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _goal_snapshot():
    try:
        from . import goals
        g = goals.snapshot()
        return g["text"][:160] if g else None
    except (ImportError, AttributeError, KeyError, TypeError):
        return None


CONTRACT_VERSION = 2
                                                                  
                                                                     
ACTION_STATUSES = frozenset(
    {"queued", "in_flight", "awaiting", "done", "failed", "cancelled"})
ACTIONS_CAP = 50
ACTION_FIELDS = frozenset({"id", "kind", "label", "status", "target",
                           "reason", "undo_ref", "at", "options",
                           "prompt_id", "delivery"})
                                                                    
                                          
BUSY = frozenset(_status.BUSY)
                                                                        
COALESCED = frozenset({"level"})


def result_status(result: str) -> str:
    if result.startswith(("INTERRUPTED", "SKIP", "BLOCKED",
                          "NO_ANSWER")):
        return "cancelled"
    if result.startswith(("ERROR", "REFUS", "FAIL", "ABORT", "STALL",
                          "UNPROVEN")):
        return "failed"
    return "done"


class State:

    def __init__(self, state_file=config.STATE_FILE, write_initial=True):
        self._file = state_file
        self._lock = threading.Lock()
        self.status = "idle"
        self.transcript = ""
        self.answer = ""
        self.result = ""
        self.choices = []
        self.prompt_id = ""                                            
        self.source = ""                                                                        
        self.confirm = None                                                                               
        self.points = []
        self.drawings = []                                                    
        self.steps = []
                                                                      
                                                                
        self.teach = None
                                                                     
                                                                      
        self.actions = []
        self._action_seq = 0
        self.suggestion = None
        self.guide = None                                                  
        self.chips = None                                                        
        self.focus = {}                                               
                                                                   
                                                               
        self.note = None
        self.confirmed = set()                                     
        self.pending = None
        self.level = 0.0
        self.tasks = {}
        self.history = []
        self.error = ""
        self.error_code = ""                                           
        self.error_detail = ""                        
        self.health = {}                                                   
        self.mic = ""                                                     
        self.spend = {}                                                   
        self.rate_prompt = None                                         
        self.dev = {"on": False, "runs_left": 0}                      
        self.started_at = _now()
        self.heartbeat_at = None
        self._last_blob = None                                
        self.meta = {"seq": 0, "updated_at": self.started_at,
                     "contract_version": CONTRACT_VERSION, "turn_id": None}
        self._bus = None                                                
        if write_initial:
            self._write_locked()

    def snapshot(self) -> dict:
        with self._lock:
            return self.snapshot_unlocked()

    def apply(self, fields: dict) -> None:
        with self._lock:
            self._apply_locked(fields)

    def _apply_locked(self, fields: dict) -> None:
        status = fields.get("status")
                                                             
                                                               
        if status is not None and status not in ("acting", "awaiting_choice")\
                and "guide" not in fields:
            self.guide = None
                                                                          
                                     
        if status == "listening" and "chips" not in fields:
            self.chips = None
                                                                      
                       
        if status == "listening" and "rate_prompt" not in fields:
            self.rate_prompt = None
                                                                     
                                                                       
        if status == "listening" and "error_code" not in fields:
            self.error_code = ""
            self.error_detail = ""
                                                                  
                                                                
        if status is not None and status != "speaking"\
                and "points" not in fields:
            self.points = []
        if status is not None and status != "speaking"\
                and "drawings" not in fields:
            self.drawings = []
                                                                  
        if status is not None and status != "speaking"\
                and "teach" not in fields:
            self.teach = None
                                                                     
                                                                  
        if status is None and self.status != "speaking":
            fields = {k: v for k, v in fields.items()
                      if k not in ("points", "drawings", "teach")}
        for k, v in fields.items():
            if hasattr(self, k):
                setattr(self, k, v)

    def transition(self, status: str, **fields) -> None:
        if self._bus is not None:
            self._bus.publish(None, status=status, **fields)
            return
        with self._lock:
            self._apply_locked({"status": status, **fields})
            self._write_locked()

    def set_level(self, level: float) -> None:
        if self._bus is not None:
            self._bus.publish(None, level=level)
            return
        with self._lock:
            self.level = level
            self._write_locked()

    def push_history(self, turn: dict, keep: int = 20) -> None:
        with self._lock:
            self.history.append(turn)
            self.history = self.history[-keep:]
            self._write_locked()

                                                                        
    def action_add(self, kind: str, label: str, turn: str | None = None,
                   **kw) -> str:
        if self._bus is not None:
            return self._bus.action_add(kind, label, turn=turn, **kw)
        with self._lock:
            entry = self._add_action_locked(kind, label, **kw)
            self._write_locked()
            return entry["id"]

    def action_set(self, action_id: str, turn: str | None = None,
                   **fields) -> None:
        if self._bus is not None:
            self._bus.action_set(action_id, turn=turn, **fields)
            return
        with self._lock:
            self._set_action_locked(action_id, fields)
            self._write_locked()

    def action_resolve(self, kind: str, turn: str | None = None,
                       **fields) -> None:
        if self._bus is not None:
            self._bus.action_resolve(kind, turn=turn, **fields)
            return
        with self._lock:
            self._resolve_action_locked(kind, fields)
            self._write_locked()

    def _add_action_locked(self, kind, label, **kw) -> dict:
        self._action_seq += 1
        status = kw.get("status", "queued")
        entry = {"id": f"a{self._action_seq}",
                 "kind": str(kind)[:40] or "action",
                 "label": str(label)[:120],
                 "status": status if status in ACTION_STATUSES
                 else "queued",
                 "target": str(kw.get("target") or "")[:160],
                 "reason": str(kw.get("reason") or "")[:200],
                 "undo_ref": kw.get("undo_ref"),
                 "at": _now()}
        options = kw.get("options")
        if options:
            entry["options"] = [str(o)[:120] for o in list(options)][:8]
        prompt_id = str(kw.get("prompt_id") or "")
        if prompt_id:
            entry["prompt_id"] = prompt_id[:80]
        delivery = str(kw.get("delivery") or "")
        if delivery:
            entry["delivery"] = delivery[:24]
        self.actions.append(entry)
        if len(self.actions) > ACTIONS_CAP:
            del self.actions[:len(self.actions) - ACTIONS_CAP]
        return entry

    def _set_action_locked(self, action_id, fields) -> bool:
        for entry in reversed(self.actions):
            if entry.get("id") == action_id:
                _merge_action(entry, fields)
                return True
        return False

    def _resolve_action_locked(self, kind, fields) -> bool:
        for entry in reversed(self.actions):
            if entry.get("kind") == kind\
                    and entry.get("status") == "awaiting":
                _merge_action(entry, fields)
                return True
        return False

    def _write_locked(self) -> None:
        if self._bus is not None:
            return                                            
        try:
            blob = json.dumps(self.snapshot_unlocked())
            if blob == getattr(self, "_last_blob", None):
                return                                                      
            self._last_blob = blob
            atomic_write(self._file, blob)
        except OSError:
            pass

    def snapshot_unlocked(self) -> dict:
        return {
            "status": self.status,
            "transcript": self.transcript,
            "answer": self.answer,
            "result": self.result,
            "choices": list(self.choices),
            "prompt_id": self.prompt_id,
            "source": self.source,
            "confirm": dict(self.confirm) if self.confirm else None,
            "points": list(self.points),
            "drawings": list(self.drawings),
            "steps": list(self.steps),
            "teach": dict(self.teach) if self.teach else None,
            "actions": [dict(a) for a in self.actions],
            "suggestion": self.suggestion,
            "guide": self.guide,
            "chips": self.chips,
            "focus": dict(self.focus),
            "note": dict(self.note) if isinstance(self.note, dict)
            else self.note,
            "goal": _goal_snapshot(),
            "level": self.level,
            "tasks": dict(self.tasks),
            "error": self.error,
            "error_code": self.error_code,
            "error_detail": self.error_detail,
            "health": {k: dict(v) for k, v in self.health.items()},
            "mic": self.mic,
            "spend": dict(self.spend),
            "rate_prompt": dict(self.rate_prompt)
            if self.rate_prompt else None,
            "dev": dict(self.dev),
            "started_at": self.started_at,
            "heartbeat_at": self.heartbeat_at,
            **self.meta,
        }


def _merge_action(entry: dict, fields: dict) -> None:
    for k, v in fields.items():
        if k == "id" or k not in ACTION_FIELDS:
            continue
        if k == "status":
            if v in ACTION_STATUSES:
                entry["status"] = v
        elif k == "options" and v is not None:
            entry["options"] = [str(o)[:120] for o in list(v)][:8]
        elif isinstance(v, str):
            entry[k] = v[:200]
        else:
            entry[k] = v


def atomic_write(path, blob: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(blob)
    os.replace(tmp, path)


TOPICS = frozenset({"state", "health", "tasks", "events"})


def topic_of(ev: dict) -> str:
    if ev.get("type") == "state":
        return "state"
    name = ev.get("name", "")
    if name == "health_changed":
        return "health"
    if name.startswith("task_"):
        return "tasks"
    return "events"


class Subscription:

    def __init__(self, maxsize: int, snapshot: dict, topics=None):
        self.maxsize = maxsize
        self.snapshot = snapshot
        self.topics = frozenset(topics) if topics is not None else None
        self.closed = False
        self._q = collections.deque()
        self._cv = threading.Condition()

    def _offer(self, ev: dict) -> bool:
        if self.topics is not None and topic_of(ev) not in self.topics:
            return not self.closed
        with self._cv:
            if self.closed:
                return False
            if len(self._q) >= self.maxsize:
                self._q.clear()
                self._q.append({"type": "event", "name": "overflow"})
                self.closed = True
                self._cv.notify_all()
                return False
            self._q.append(ev)
            self._cv.notify_all()
            return True

    def get(self, timeout: float | None = None):
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cv:
            while not self._q:
                if self.closed:
                    return None
                left = None if deadline is None\
                    else deadline - time.monotonic()
                if left is not None and left <= 0:
                    return None
                self._cv.wait(left)
            return self._q.popleft()

    def close(self) -> None:
        with self._cv:
            self.closed = True
            self._cv.notify_all()


class TurnState:

    def __init__(self, bus: "StateBus", turn_id: str):
        self._bus = bus
        self.turn_id = turn_id

    def transition(self, status: str, **fields) -> None:
        self._bus.publish(self.turn_id, status=status, **fields)

    def set_level(self, level: float) -> None:
        self._bus.publish(self.turn_id, level=level)

    def push_history(self, turn: dict, keep: int = 20) -> None:
        self._bus.state.push_history(turn, keep)

    def action_add(self, kind: str, label: str, **kw) -> str:
        kw.pop("turn", None)                                         
        return self._bus.action_add(kind, label, turn=self.turn_id, **kw)

    def action_set(self, action_id: str, **fields) -> None:
        fields.pop("turn", None)
        self._bus.action_set(action_id, turn=self.turn_id, **fields)

    def action_resolve(self, kind: str, **fields) -> None:
        fields.pop("turn", None)
        self._bus.action_resolve(kind, turn=self.turn_id, **fields)

    def emit_event(self, event: str, **data) -> None:
        if self._bus.current_turn() == self.turn_id:
            self._bus.emit_event(event, **data)

    def snapshot(self) -> dict:
        return self._bus.snapshot()

    def __getattr__(self, name):
        return getattr(self._bus.state, name)


class StateBus:

    def __init__(self, state: State | None = None, state_file=None,
                 rate_hz: float = 12.0, heartbeat_s: float = 15.0,
                 autostart: bool = True):
        if state is None:
            state = State(state_file=state_file, write_initial=False)\
                if state_file else State(write_initial=False)
        self.state = state
        self._file = state._file
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._interval = 1.0 / rate_hz
        self._heartbeat_s = heartbeat_s
        self._turn = _new_turn_id()
        self._seq = 0
        self._last_write = 0.0
        self._last_beat = time.monotonic()
        self._dirty = False
        self._paused = False
        self._pending_diff: dict = {}
        self._subs: list[Subscription] = []
        self._stop = False
        self.write_count = 0
        self._last_core = None
        state._bus = self
        with self._lock:
            self.state.meta["turn_id"] = self._turn
            self._write_locked()
        self._thread = None
        if autostart:
            self._thread = threading.Thread(
                target=self._run, name="state-bus", daemon=True)
            self._thread.start()

                                                                        
    def begin_turn(self) -> str:
        with self._lock:
            self._turn = _new_turn_id()
                                                                       
                                                     
            if self.state.rate_prompt:
                self.publish(None, rate_prompt=None)
            return self._turn

    def current_turn(self) -> str:
        return self._turn

    def turn(self, turn_id: str) -> TurnState:
        return TurnState(self, turn_id)

                                                                        
    def publish(self, turn_id, *, coalesce: bool = False, **fields) -> bool:
        with self._lock:
            if turn_id is not None and turn_id != self._turn:
                self._drop(turn_id, fields)
                return False
            before = self.state.snapshot()
            self.state.apply(fields)
            after = self.state.snapshot()
            diff = {k: v for k, v in after.items()
                    if before.get(k) != v and k not in _META_KEYS}
            self._cv.notify_all()                                     
            if not diff:
                return True
            self._pending_diff.update(diff)
            self._dirty = True
            if self._paused:
                return True
            lazy = coalesce or set(diff) <= COALESCED
            if lazy and time.monotonic() - self._last_write < self._interval:
                return True                                   
            self._write_locked()
            return True

    def transition(self, status: str, **fields) -> bool:
        return self.publish(None, status=status, **fields)

    def _drop(self, turn_id, fields) -> None:
        try:
            from . import trace
            trace.emit(turn_id, "stale_publish", "state",
                       {"current": self._turn,
                        "fields": sorted(fields)[:12]})
        except (ImportError, AttributeError, TypeError):
            pass

                                                                         
    def publish_action(self, turn_id, op) -> bool:
        with self._lock:
            if turn_id is not None and turn_id != self._turn:
                self._drop(turn_id, {"actions": True})
                return False
            with self.state._lock:
                before = [dict(a) for a in self.state.actions]
                op(self.state)
                after = [dict(a) for a in self.state.actions]
            if before == after:
                return True
            self._pending_diff["actions"] = after
            self._dirty = True
            if not self._paused:
                self._write_locked()
            return True

    def action_add(self, kind: str, label: str, turn: str | None = None,
                   **kw) -> str:
        box = {}

        def op(s: State) -> None:
            box["id"] = s._add_action_locked(kind, label, **kw)["id"]

        return box.get("id", "") if self.publish_action(turn, op) else ""

    def action_set(self, action_id: str, turn: str | None = None,
                   **fields) -> None:
        self.publish_action(
            turn, lambda s: s._set_action_locked(action_id, fields))

    def action_resolve(self, kind: str, turn: str | None = None,
                       **fields) -> None:
        self.publish_action(
            turn, lambda s: s._resolve_action_locked(kind, fields))

                                                                         
    def _write_locked(self) -> None:
        self._seq += 1
        now = _now()
        meta = self.state.meta
        meta.update(seq=self._seq, updated_at=now,
                    contract_version=CONTRACT_VERSION,
                    turn_id=self._turn)
        snap = self.state.snapshot()
        diff, self._pending_diff = self._pending_diff, {}
        self._dirty = False
        self._last_write = time.monotonic()
        self.write_count += 1
        try:
            atomic_write(self._file, json.dumps(snap))
        except OSError:
            pass
        if diff:
            diff.update(seq=self._seq, updated_at=now, turn_id=self._turn)
            self._fan_out({"type": "state", "seq": self._seq,
                           "diff": diff})

    def _fan_out(self, ev: dict) -> None:
        for sub in list(self._subs):
            if not sub._offer(ev):
                self._subs.remove(sub)

    def emit_event(self, event: str, **data) -> None:
        with self._lock:
            self._fan_out({"type": "event", "name": event, "data": data})

                                                                        
    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False
            if self._dirty:
                self._write_locked()

                                                                        
    def subscribe(self, maxsize: int = 256, topics=None) -> Subscription:
        with self._lock:
            sub = Subscription(maxsize, self.state.snapshot(), topics)
            self._subs.append(sub)
            return sub

    def unsubscribe(self, sub: Subscription) -> None:
        sub.close()
        with self._lock:
            if sub in self._subs:
                self._subs.remove(sub)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

                                                                        
    def snapshot(self) -> dict:
        return self.state.snapshot()

    def __getattr__(self, name):
                                                                    
                                                            
        if name == "state" or name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.state, name)

                                                                        
    def _run(self) -> None:
        with self._lock:
            while not self._stop:
                now = time.monotonic()
                wait = 1.0
                if self._dirty and not self._paused:
                    due = self._last_write + self._interval - now
                    if due <= 0:
                        self._write_locked()
                        continue
                    wait = min(wait, due)
                if self.state.status in BUSY:
                    due = self._last_beat + self._heartbeat_s - now
                    if due <= 0:
                        self._last_beat = now
                        self.state.apply({"heartbeat_at": _now()})
                        self._pending_diff["heartbeat_at"] =\
                            self.state.heartbeat_at
                        self._dirty = True
                        if not self._paused:
                            self._write_locked()
                        continue
                    wait = min(wait, due)
                else:
                    self._last_beat = now
                self._cv.wait(wait)

    def close(self) -> None:
        with self._lock:
            self._stop = True
            self._cv.notify_all()
            for s in self._subs:
                s.close()
            self._subs.clear()
        if self._thread is not None\
                and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)


_META_KEYS = frozenset({"seq", "updated_at", "contract_version", "turn_id"})


def action_add(state, kind: str, label: str, **kw) -> str:
    fn = getattr(state, "action_add", None)
    if not callable(fn):
        return ""
    try:
        out = fn(kind, label, **kw)
    except Exception:
        return ""
    return out if isinstance(out, str) else ""


def action_set(state, action_id: str, **fields) -> None:
    if not action_id:
        return
    fn = getattr(state, "action_set", None)
    if not callable(fn):
        return
    try:
        fn(action_id, **fields)
    except Exception:
        pass


def action_resolve(state, kind: str, **fields) -> None:
    fn = getattr(state, "action_resolve", None)
    if not callable(fn):
        return
    try:
        fn(kind, **fields)
    except Exception:
        pass


def _new_turn_id() -> str:
    import secrets                                                          
    return f"t{secrets.token_hex(4)}"
