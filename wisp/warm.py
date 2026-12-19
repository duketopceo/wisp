from __future__ import annotations

import os
import socket
import subprocess
import tempfile
import threading
from contextlib import suppress
from urllib.parse import urlparse

SILENCE_S = 0.25                                                         
JOIN_S = 1.0                                                 
_CURRENT: "Warm | None" = None
_LOCK = threading.Lock()


def enabled(cfg: dict) -> bool:
    return str((cfg or {}).get("voice", {}).get("warm", "true")).lower()\
        != "false"


def hosts(cfg: dict) -> list:
    from . import brain, config, tts_groq, turn_router
    urls = []
    with suppress(Exception):
        urls.append(config.stt_settings(cfg)["base_url"])
    with suppress(Exception):
        urls.append(brain.provider(cfg).get("base_url"))
    with suppress(Exception):
        spec = turn_router.settings(cfg).get("model", "")
        if spec:
            routed = dict(cfg, brain={**(cfg.get("brain") or {}),
                                      "default": spec})
            urls.append(brain.provider(routed).get("base_url"))
    with suppress(Exception):
        if tts_groq.provider(cfg) == "groq":
            urls.append(tts_groq.base_url(cfg))
    out = []
    for u in urls:
        h = urlparse(str(u or "")).hostname
        if h and h not in out:
            out.append(h)
    return out


class Warm:
    def __init__(self, cfg: dict, resolve=None, spawn=None, player=None):
        self.cfg = cfg
        self._resolve = resolve or (lambda h: socket.getaddrinfo(h, 443))
        self._spawn = spawn or (lambda argv: subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True))
        self._player = player
        self._stop = threading.Event()
        self._proc = None
        self._tmp = ""
        self._lock = threading.Lock()
        self.resolved: list = []
        self.woke = False
        self.claimed = False
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="wisp-warm")

    def start(self) -> "Warm":
        self._thread.start()
        return self

    def _run(self) -> None:
        try:
            for h in hosts(self.cfg):
                if self._stop.is_set():
                    return
                with suppress(Exception):
                    self._resolve(h)
                    self.resolved.append(h)
            if not self._stop.is_set():
                self._wake_audio()
        except Exception:                                             
            pass

    def _wake_audio(self) -> None:
        from . import speech, stt_stream
        if not speech.voice_enabled(self.cfg):
            return
        argv_for = self._player
        if argv_for is None:
            from . import tts_groq
            argv_for = tts_groq.player_argv
        fd, path = tempfile.mkstemp(prefix="wisp-warm-", suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(stt_stream.wav_bytes(
                    b"\0\0" * int(stt_stream.RATE * SILENCE_S)))
        except OSError:
            return
        with self._lock:
            self._tmp = path
        argv = argv_for(path)
        if argv is None or self._stop.is_set():
            return
        proc = self._spawn(argv)
        with self._lock:
            self._proc = proc
        self.woke = True
        if self._stop.is_set():
            self._release()
            return
        with suppress(Exception):
            proc.wait(timeout=2)

    def _release(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            tmp, self._tmp = self._tmp, ""
        if proc is not None and proc.poll() is None:
            with suppress(Exception):
                proc.kill()
                proc.wait(timeout=1)
        if tmp:
            with suppress(OSError):
                os.unlink(tmp)

    def join(self, timeout: float = JOIN_S) -> None:
        if self._thread.is_alive():
            self._thread.join(timeout)

    def close(self) -> None:
        self._stop.set()
        self._release()
        self.join()
        self._release()


def begin(cfg: dict, **kw) -> "Warm | None":
    global _CURRENT
    if not enabled(cfg):
        return None
    with _LOCK:
        old, _CURRENT = _CURRENT, None
    if old is not None:
        old.close()
    w = Warm(cfg, **kw)
    with _LOCK:
        _CURRENT = w
    return w.start()


def claim() -> "Warm | None":
    global _CURRENT
    with _LOCK:
        w, _CURRENT = _CURRENT, None
    if w is not None:
        w.claimed = True
    return w


def discard() -> None:
    w = claim()
    if w is not None:
        w.claimed = False
        w.close()
