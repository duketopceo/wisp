from __future__ import annotations

import contextlib
import pathlib
import sys
import threading

from . import config, hypr

NAME = "wisp"
MAX_CHOICES = 9
ACTIVE: "Keys | None" = None                                           


def runner_for(sock) -> list:
    return [sys.executable,
            str(pathlib.Path(__file__).with_name("fastkey.py")),
            "--sock", str(sock)]


def mode_for(status: str, n_choices: int = 0) -> str:
    if status == "awaiting_choice":
        return f"choose:{min(int(n_choices), MAX_CHOICES)}"\
            if n_choices > 0 else "stop"
    if status == "acting":
        return "stop"
    return ""


def entries(mode: str, runner: list) -> list:
    out = [hypr.SubmapBind("escape", runner + ["interrupt"],
                           then_reset=True)]
    if mode.startswith("choose:"):
        n = int(mode.partition(":")[2])
        out.append(hypr.SubmapBind("return", runner + ["choice", "1"]))
        out += [hypr.SubmapBind(str(i), runner + ["choice", str(i)])
                for i in range(1, n + 1)]
    return out


class Keys:
    def __init__(self, runner: list | None = None, log=None):
        self._runner = runner or runner_for(config.SOCK_FILE)
        self._log = log or (lambda m: None)
        self._lock = threading.RLock()
        self.mode = ""                                 
        self.handle = None
        self.defined = ""                                     
        self.active = False                                  
        self.conflicts: list = []
        self._suspended = 0
        self._sub = None
        self._bus = None
        self._stop = threading.Event()
        self._thread = None

                                                                   
    def start(self) -> None:
        try:
            hypr.leave_submap(force=True)
        except hypr.HyprError as e:
            self._log(f"keys: stale submap cleanup failed: {e}")

    def sync(self, status: str, n_choices: int = 0) -> None:
        want = mode_for(status, n_choices)
        with self._lock:
            if want == self.mode:
                return
            self.mode = want
            if self._suspended:
                return                                          
            self._apply()

    def _apply(self) -> None:
        if self.active:
            self._leave()
        if not self.mode:
            return
        try:
            clash = hypr.submap_conflicts(NAME)
            if clash:
                self.conflicts = clash
                self._log("keys: submap conflict, keyboard path off: "
                          + ", ".join(str(b.get("key")) for b in clash))
                return
            self.conflicts = []
            self.handle = hypr.define_submap(
                NAME, entries(self.mode, self._runner), check=False)
            self.defined = self.mode
            hypr.enter_submap(self.handle)
            self.active = True
        except (hypr.HyprError, ValueError) as e:
            self._log(f"keys: submap unavailable, voice/mouse only: {e}")

    def _leave(self) -> bool:
        try:
            hypr.leave_submap(force=True)
        except hypr.HyprError as e:
            self._log(f"keys: submap leave failed: {e}")
            return False
        self.active = False
        return True

    @contextlib.contextmanager
    def suspended(self):
        with self._lock:
            was = self.active
            if was and not self._leave():
                raise RuntimeError("cannot inject keys: leaving the Wisp submap failed")
            self._suspended += 1
        try:
            yield
        finally:
            with self._lock:
                self._suspended -= 1
                if self._suspended == 0 and self.mode:
                    if was and self.defined == self.mode and self.handle:
                        try:
                            hypr.enter_submap(self.handle)
                            self.active = True
                        except hypr.HyprError as e:
                            self._log(f"keys: re-enter failed: {e}")
                    else:
                        self._apply()

                                                                   
    def attach(self, bus) -> threading.Thread:
        self._sub = bus.subscribe(maxsize=256)
        self._bus = bus
        view = dict(self._sub.snapshot)
        self._stop.clear()

        def run():
            self.sync(view.get("status", ""), len(view.get("choices") or []))
            while not self._stop.is_set():
                ev = self._sub.get(0.2)
                if ev is None or ev.get("type") != "state":
                    continue
                view.update(ev["diff"])
                self.sync(view.get("status", ""),
                          len(view.get("choices") or []))
        self._thread = threading.Thread(target=run, name="wisp-keys",
                                        daemon=True)
        self._thread.start()
        return self._thread

    def detach(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None
        if self._sub is not None:
            try:
                self._bus.unsubscribe(self._sub)
            except Exception:
                pass
            self._sub = None

    def stop(self) -> None:
        self.detach()
        with self._lock:
            self.mode = ""
            if self.active:
                self._leave()


def suspended():
    k = ACTIVE
    return k.suspended() if k is not None else contextlib.nullcontext()
