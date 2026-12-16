"""Key-down warm-up: pay the cold costs while the key is held.

At key-down a daemon thread (a) resolves the hosts the turn will call
(speech to text, the answer brain, hosted voice), so the first request does
not wait on DNS, and (b) wakes the audio output with a short silent clip, so
the first syllable does not pay device spin-up (a sleeping USB or Bluetooth
sink). Nothing is sent to any host and nothing is spent.

Opt-in `[voice] preconnect = "true"` goes one step further: it opens TCP and
TLS to the host the route will call and parks the connection where the
turn's first call finds it (the keep-alive pool behind `cancel.urlopen`;
OpenRouter through the SDK is skipped, since its pool cannot be warmed from
outside). No request, no header and no body is sent. Local-only brains and cancelled presses
skip it; a cancelled press closes what it opened.

Exactly one warm-up runs per press (`begin` replaces an unclaimed one). The
key-up path `claim`s it; a cancelled press `discard`s it, which stops the
thread and the silent clip and waits for both. Any failure is swallowed:
the turn then takes the cold path, with the same result. `[voice] warm =
"false"` turns it off.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
import tempfile
import threading
from contextlib import suppress
from urllib.parse import urlparse

SILENCE_S = 0.25        # long enough to open the sink, too short to hear
JOIN_S = 1.0            # most `discard` waits for the thread
_CURRENT: "Warm | None" = None
_LOCK = threading.Lock()


def enabled(cfg: dict) -> bool:
    return str((cfg or {}).get("voice", {}).get("warm", "true")).lower() \
        != "false"


def preconnect_enabled(cfg: dict) -> bool:
    """`[voice] preconnect = "true"` (opt-in, default off)."""
    return str((cfg or {}).get("voice", {}).get("preconnect", "false")) \
        .lower() == "true"


def local_only(p: dict) -> bool:
    """A brain that never leaves this machine (or has no endpoint): there
    is no TLS to warm."""
    if p.get("kind") in ("ollama", "cli"):
        return True
    host = (urlparse(str(p.get("base_url") or "")).hostname or "").lower()
    if not host or host == "localhost" or host.endswith(
            (".localhost", ".local", ".internal", ".lan")):
        return True
    with suppress(ValueError):
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    return False


def route_providers(cfg: dict) -> list:
    """The remote brain provider(s) this press's turn will call: the
    default model and, when the router picks another, the router's. One
    per distinct endpoint; local-only brains are left out."""
    from . import brain, turn_router
    out = []
    with suppress(Exception):
        out.append(brain.provider(cfg))
    with suppress(Exception):
        spec = turn_router.settings(cfg).get("model", "")
        if spec:
            out.append(brain.provider(dict(
                cfg, brain={**(cfg.get("brain") or {}), "default": spec})))
    seen, keep = set(), []
    for p in out:
        k = (p.get("base_url") or "").rstrip("/")
        if k and k not in seen and not local_only(p):
            seen.add(k)
            keep.append(p)
    return keep


def connect(p: dict):
    """Open the connection the provider's next call will use, sending no
    request. Every host on the urllib path warms the keep-alive pool
    `cancel.urlopen` draws from. OpenRouter through the SDK is skipped
    (None): the SDK's own pool cannot be warmed from outside, and the
    first call connects cold."""
    from . import cancel, openrouter_sdk
    if openrouter_sdk.wanted(p):
        return None
    return cancel.preconnect(p["base_url"])


def hosts(cfg: dict) -> list:
    """Hostnames this turn is likely to call, de-duplicated, in order."""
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
    def __init__(self, cfg: dict, resolve=None, spawn=None, player=None,
                 connect=None):
        self.cfg = cfg
        self._connect = connect or globals()["connect"]
        self._handles: list = []
        self.connected: list = []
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
            if preconnect_enabled(self.cfg):
                self._preconnect()
            if not self._stop.is_set():
                self._wake_audio()
        except Exception:    # noqa: BLE001 - warming must never raise
            pass

    def _preconnect(self) -> None:
        for p in route_providers(self.cfg):
            if self._stop.is_set():
                return
            try:
                h = self._connect(p)
            except Exception:    # noqa: BLE001 - the turn connects cold
                continue
            if h is None:
                continue
            with self._lock:
                self._handles.append(h)
            self.connected.append(p.get("base_url"))
            if self._stop.is_set():      # cancelled while connecting
                self._drop_connections()
                return

    def _drop_connections(self) -> None:
        with self._lock:
            handles, self._handles = self._handles, []
        for h in handles:
            with suppress(Exception):
                h.close()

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
        """Stop the thread and the silent clip, wait for both."""
        self._stop.set()
        self._release()
        self.join()
        self._release()
        self._drop_connections()


def begin(cfg: dict, **kw) -> "Warm | None":
    """Key-down: start the one warm-up for this press."""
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
    """Key-up: take the press's warm-up (it finishes on its own)."""
    global _CURRENT
    with _LOCK:
        w, _CURRENT = _CURRENT, None
    if w is not None:
        w.claimed = True
    return w


def discard() -> None:
    """A cancelled press: release the warm-up's thread and audio."""
    w = claim()
    if w is not None:
        w.claimed = False
        w.close()
