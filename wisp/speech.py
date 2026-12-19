
import os
import queue
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time

_LOCK = threading.Lock()
_NOTED: set = set()                                                  
_PROC: subprocess.Popen | None = None


def local_usable(cfg: dict) -> bool:
    cmd = str(((cfg or {}).get("voice") or {}).get("cmd", "")).strip()
    if cmd:
        try:
            first = shlex.split(cmd)[0]
        except (ValueError, IndexError):
            return False
        return bool(shutil.which(first))
    from . import platform
    return platform.tts_binary() is not None


def voice_enabled(cfg: dict) -> bool:
    raw = ((cfg or {}).get("voice") or {}).get("enabled", "auto")
    v = str(raw).strip().lower() or "auto"
    if v == "true":
        return True
    if v != "auto":
        return False
    from . import tts_groq
    return tts_groq.available(cfg)


def backend(cfg: dict) -> tuple:
    from . import tts_groq
    if not voice_enabled(cfg):
        raw = str(((cfg or {}).get("voice") or {}).get("enabled", "auto"))
        return "off", (f"[voice] enabled = {raw.strip()}"
                       if raw.strip().lower() not in ("", "auto")
                       else "auto: no Groq key (set one, or enabled = true for espeak)")
    local = "cmd" if str(((cfg or {}).get("voice") or {}).get(
        "cmd", "")).strip() else "espeak"
    if tts_groq.provider(cfg) != "groq":
        why = f"provider = {tts_groq.provider(cfg)}"
    elif not tts_groq.available(cfg):
        why = "no Groq key or no audio player"
    else:
        wait = tts_groq.backoff_until()
        if tts_groq._now() >= wait:
            return "groq", "Groq key resolves"
        why = f"Groq backing off until {tts_groq.fmt_time(wait)}"
    if not local_usable(cfg):
        return "off", why + "; no local voice installed"
    return local, why


SPEED_MIN, SPEED_MAX = 0.5, 1.5
SPEED_STEPS = (0.5, 0.75, 1.0, 1.25, 1.5)


def speed(cfg: dict) -> float:
    raw = (cfg.get("voice") or {}).get("speed", "")
    try:
        v = float(raw) if str(raw).strip() else 1.0
    except (TypeError, ValueError):
        return 1.0
    if v != v:            
        return 1.0
    return min(SPEED_MAX, max(SPEED_MIN, v))


def sentence_ms(text: str, cfg: dict | None = None) -> int:
    from . import platform
    words = len((text or "").split())
    if not words:
        return 0
    wpm = platform.ESPEAK_WPM * speed(cfg or {})
    return int(round(words / wpm * 60000))


def voice_for(cfg: dict, lang: str) -> tuple:
    from . import lang as _lang
    from . import platform
    return _lang.voice(cfg, lang, platform.tts_binary())


def _argv(cfg: dict, lang: str = "") -> list[str] | None:
    cmd = cfg.get("voice", {}).get("cmd", "")
    rate = speed(cfg)
    voice = ""
    if lang:
        voice, _fallback = voice_for(cfg, lang)
    if cmd:
        try:
            parts = shlex.split(cmd)
        except ValueError:
            return None
        if not parts:
            return None
                                                               
        parts = [p.replace("{rate}", f"{rate:g}") for p in parts]
        if lang:
                                                                       
            parts = [p.replace("{lang}", lang).replace(
                "{voice}", voice or lang) for p in parts]
        return [p for p in parts if p != "{text}"]
    from . import platform
    return platform.tts_argv(rate, voice) if voice\
        else platform.tts_argv(rate)


def _stdin_for(msg: str):
    f = tempfile.TemporaryFile()
    f.write(msg.encode("utf-8"))
    f.seek(0)
    return f


def speak(msg: str, cfg: dict) -> subprocess.Popen | None:
    global _PROC
    if not msg or not voice_enabled(cfg):
        return None
    if backend(cfg)[0] == "groq":
        return _speak_groq(msg, cfg)
    argv = _argv(cfg)
    if argv is None:
        return None
    try:
        with _stdin_for(msg) as fin:
            proc = subprocess.Popen(argv, stdin=fin,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
    except OSError:
        return None
    with _LOCK:
        old, _PROC = _PROC, proc
    _kill(old)
    return proc


class _GroqCall:

    def __init__(self, speaker):
        self._sp = speaker
        self._done = threading.Event()

    def poll(self):
        return 0 if self._done.is_set() or self._sp._stopped.is_set()\
            else None

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            left = None if end is None else end - time.monotonic()
            if left is not None and left <= 0:
                raise subprocess.TimeoutExpired("groq-speak", timeout)
            self._done.wait(0.02 if left is None else min(0.02, left))
        return 0

    def terminate(self):
        self._sp.stop()

    kill = terminate


def _speak_groq(msg: str, cfg: dict) -> "_GroqCall":
    global _PROC
    sp = SentenceSpeaker(cfg)
    call = _GroqCall(sp)
                                                                     
                                                                    
    with _LOCK:
        old, _PROC = _PROC, call
    _kill(old)
    sp.finish(msg, on_done=call._done.set)
    return call


def is_speaking() -> bool:
    with _LOCK:
        p = _PROC
    return p is not None and p.poll() is None


def on_exit(proc: subprocess.Popen, cb) -> None:
    def _watch():
        global _PROC
        proc.wait()
        with _LOCK:
            if _PROC is proc:
                _PROC = None
        cb()
    threading.Thread(target=_watch, daemon=True).start()


def _kill(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def stop() -> None:
    global _PROC
    with _LOCK:
        proc, _PROC = _PROC, None
        speakers = list(_SPEAKERS)
    for sp in speakers:
        sp.stop()
    _kill(proc)


_SPEAKERS: list = []
                                                                        
                                                                      
_SENTENCE = re.compile(r"(.+?[.!?\u2026][\"')\]]*)\s+", re.S)
                                                                          
                                                                         
FIRST_CLAUSE_MIN = 28
_CLAUSE = re.compile(
    r"(.{%d,}?[,;:\u2014\u2013][\"')\]]*)\s+" % FIRST_CLAUSE_MIN, re.S)


class SentenceSpeaker:

    def __init__(self, cfg: dict, token=None, on_sentence=None,
                 on_audio=None, on_voice=None):
        self._cfg = cfg
        self._token = token
        self._on_sentence = on_sentence
        self._on_audio = on_audio                                  
        self._on_voice = on_voice                                              
        self._plock = threading.Lock()                                
        self._items: list = []                                           
        self._pending: list = []                                           
        self._seen = 0                                           
        self.enabled = voice_enabled(cfg)
        self._early_clause = cfg.get("voice", {}).get(
            "early_clause", "true") != "false"
        self.lang = ""                                                   
        self.started = False
        self.sentence_ms = 0                                                  
        self.spoken: list = []
        self._consumed = 0                                            
        self._head = ""                                                   
        self._noted = False                                       
        self._q: queue.Queue = queue.Queue()
        self._stopped = threading.Event()
        self._worker = None
        self._proc = None
        self._lock = threading.Lock()
        self._jlock = threading.Lock()                           
        self._order: list = []                                         
        self._fetcher = None                                     
        self._groq_off = False                                          
        self._t_first = 0                                                  
        self._audio_told = False
        self._voice_told = False
        if self.enabled:
            with _LOCK:
                _SPEAKERS.append(self)
            if token is not None:
                token.register_close(self.stop)

                                                                    
    def feed(self, text: str, marks=()) -> None:
        if not self.enabled or self._stopped.is_set():
            return
        self._ingest(marks)
        while True:
            m = _SENTENCE.match(text, self._consumed)
            if not m and self._early_clause and not self._items:
                m = _CLAUSE.match(text, self._consumed)
            if not m:
                return
            self._consumed = m.end()
            self._head = text[:self._consumed]
            self._enqueue(m.group(1).strip(), self._consumed)

    def finish(self, full: str, on_done=None, marks=()) -> None:
        if not self.enabled or self._stopped.is_set():
            if on_done and not self._stopped.is_set():
                on_done()
            return
        self.feed(full + " ", marks)
        tail = full[self._consumed:].strip()\
            if full.startswith(self._head) else ""
        with self._plock:
            rest, self._pending = self._pending, []
        if tail:
            self._consumed = len(full)
            self._enqueue(tail, self._consumed, rest)
        else:
            self._fire([p for _, p in rest])
        self._q.put(("done", on_done))
        self._ensure_worker()

    def _ingest(self, marks) -> None:
        marks = list(marks)
        late = []
        with self._plock:
            new, self._seen = marks[self._seen:], max(self._seen, len(marks))
            for off, pt in new:
                item = next((it for end, it in self._items if off <= end),
                            None) if off <= self._consumed else None
                if item is None:
                    self._pending.append((off, pt))
                elif item.dequeued:
                    late.append(pt)
                else:
                    item.points.append(pt)
        self._fire(late)

    def _fire(self, points) -> None:
        if points and self._on_sentence and not self._stopped.is_set():
            try:
                self._on_sentence(points)
            except Exception:
                                                                        
                                                              
                import sys
                import traceback
                traceback.print_exc(file=sys.stderr)

    def _enqueue(self, sentence: str, end: int, extra=()) -> None:
        with self._plock:
            mine = [m for m in self._pending if m[0] <= end]
            self._pending = [m for m in self._pending if m[0] > end]
            mine += extra
            item = _Item(sentence, [p for _, p in mine])
            self._items.append((end, item))
        if not sentence:
            self._fire(item.points)
            return
        self.started = True
        if not self._t_first:
            self._t_first = time.monotonic_ns()
        with self._jlock:
            self._order.append(item)
        self._q.put(("say", item))
        self._prefetch()
        self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None and not self._stopped.is_set():
                self._worker = threading.Thread(target=self._run,
                                                daemon=True)
                self._worker.start()

                                                                    
    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                kind, val = self._q.get(timeout=0.05)
            except queue.Empty:
                continue
            if kind == "done":
                self._release()
                if val and not self._stopped.is_set():
                    val()
                return
            with self._plock:
                val.dequeued = True
                points = list(val.points)
            with self._jlock:
                fetched = val.job is not None
                                                                       
                                                                           
            if not self._groq_off and (fetched or self._groq_ok()):
                self._prefetch()
                self._say_groq(val, points)
            else:
                self._say_local(val.sentence, points)
            val.done = True
            self._prefetch()
        self._release()

                                                                      
    def _say_local(self, text: str, points, fire: bool = True) -> None:
        if fire:
            self.sentence_ms = sentence_ms(text, self._cfg)
            self._fire(points)
        say = text
        if self.lang and not self._noted:
            self._noted = True
            say = self._fallback_note() + text
        argv = _argv(self._cfg, self.lang)
        if argv is None:
            return
        self._play(argv, text, stdin_text=say)

    def _play(self, argv, spoken: str, stdin_text: str | None = None) -> bool:
        global _PROC
        if self._stopped.is_set():
            return False
        try:
            if stdin_text is None:
                proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        start_new_session=True)
            else:
                with _stdin_for(stdin_text) as fin:
                    proc = subprocess.Popen(argv, stdin=fin,
                                            stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL,
                                            start_new_session=True)
        except OSError:
            return False
        with self._lock:
            self._proc = proc
        with _LOCK:
            _PROC = proc
        if self._token is not None:
            self._token.register_pid(proc)
        if self._stopped.is_set():
            _kill_now(proc)
        self.spoken.append(spoken)
        self._voice_started()
        proc.wait()
        if self._token is not None:
            self._token.unregister_pid(proc)
        with _LOCK:
            if _PROC is proc:
                _PROC = None
        with self._lock:
            self._proc = None
        return True

                                                                      
    def _groq_ok(self) -> bool:
        from . import tts_groq
        return not self._groq_off and not self.lang\
            and tts_groq.usable(self._cfg)

    def _prefetch(self) -> None:
        if self._stopped.is_set() or not self._groq_ok():
            return
        from . import tts_groq
        with self._jlock:
            if self._stopped.is_set() or self._groq_off:
                return                                                 
            prev = None
            for item in [i for i in self._order if not i.done][:2]:
                if item.job is None:
                    if self._fetcher is None:
                        self._fetcher = tts_groq.Fetcher(self._cfg)
                    item.job = _Job(item.sentence, self._fetcher,
                                    self._stopped, prev)
                    item.job.start()
                prev = item.job

    def _latch(self) -> None:
        with self._jlock:
            self._groq_off = True
            for item in self._order:
                if item.job is not None:
                    item.job.cancel()
                    item.job = None

    def _say_groq(self, item, points) -> None:
        from . import tts_groq
        job = item.job
        if job is None:                                                 
            if not self._stopped.is_set():
                self._say_local(item.sentence, points)
            return
        fired = False
        for i, chunk in enumerate(job.chunks):
                                                                       
                                                     
            got = job.get(self._stopped, tts_groq.FIRST_AUDIO_S
                          if i == 0 else None)
            if got is None:                    
                return
            if got is _TIMEOUT:
                got = tts_groq.GroqError("net", "no response in "
                                         f"{tts_groq.FIRST_AUDIO_S:g} s")
                tts_groq._trip(got, self._cfg)
                if self._fetcher is not None:
                    self._fetcher.close()                              
            path = argv = None
            if isinstance(got, tts_groq.Audio):
                path = self._wav_file(got.data)
                argv = tts_groq.player_argv(path) if path else None
            if argv is None:                                             
                self._unlink(path)
                self._latch()
                rest = " ".join(job.chunks[i:])
                self._say_local(rest, points, fire=not fired)
                return
            try:
                if not fired:
                    fired = True
                                                                      
                    self.sentence_ms = got.ms if len(job.chunks) == 1\
                        else round(got.ms * len(item.sentence)
                                   / max(1, len(chunk)))
                    self._first_audio()
                    self._fire(points)
                self._play(argv, chunk)
            finally:
                self._unlink(path)
        if not fired:
            self._fire(points)

    @staticmethod
    def _unlink(path) -> None:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass

    @staticmethod
    def _wav_file(data: bytes) -> str:
        try:
            fd, path = tempfile.mkstemp(prefix="wisp-tts-", suffix=".wav")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return path
        except OSError:
            return ""

    def _voice_started(self) -> None:
        if self._voice_told or self._on_voice is None:
            return
        self._voice_told = True
        try:
            self._on_voice()
        except Exception:                 
            pass

    def _first_audio(self) -> None:
        if self._audio_told or self._on_audio is None:
            return
        self._audio_told = True
        try:
            self._on_audio(round((time.monotonic_ns() - self._t_first)
                                 / 1e6))
        except Exception:                 
            pass

    def _fallback_note(self) -> str:
        from . import lang as _lang
        _voice, fallback = voice_for(self._cfg, self.lang)
        if not fallback or self.lang in _NOTED:
            return ""
        _NOTED.add(self.lang)
        return _lang.fallback_note(self.lang) + " "

    def _release(self) -> None:
        with _LOCK:
            if self in _SPEAKERS:
                _SPEAKERS.remove(self)

    def stop(self) -> None:
        self._stopped.set()
        with self._jlock:
            fetcher = self._fetcher
            for item in self._order:
                if item.job is not None:
                    item.job.cancel()
                    item.job = None
            self._order.clear()
        if fetcher is not None:
            fetcher.close()
        with self._lock:
            proc = self._proc
        if proc is not None:
            _kill_now(proc)
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        self._release()


_TIMEOUT = object()


class _Item:

    def __init__(self, sentence: str, points: list):
        self.sentence = sentence
        self.points = points
        self.dequeued = False
        self.done = False
        self.job = None


class _Job:

    def __init__(self, sentence: str, fetcher, stopped, prev=None):
        from . import tts_groq
        self.chunks = tts_groq.chunks(sentence)
        self._fetcher = fetcher
        self._stopped = stopped
        self._prev = prev                                                  
        self._off = threading.Event()
        self.finished = threading.Event()
        self.failed = False
        self.responding = threading.Event()                             
        self._q: queue.Queue = queue.Queue()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self) -> None:
        self._off.set()

    def _run(self) -> None:
        try:
            self._fetch_all()
        finally:
            self.finished.set()

    def _fetch_all(self) -> None:
        from . import cancel, tts_groq
        prev = self._prev
        while prev is not None and not prev.finished.wait(0.05):
            if self._off.is_set() or self._stopped.is_set():
                return
        if prev is not None and prev.failed:
                                                                  
            self._fail(tts_groq.GroqError("backoff", "earlier sentence failed"))
            return
        for chunk in self.chunks:
            if self._off.is_set() or self._stopped.is_set():
                return
            try:
                audio = self._fetcher.synth(
                    chunk, on_headers=self.responding.set)
            except cancel.Cancelled:
                return
            except tts_groq.GroqError as e:
                self._fail(e)
                return
            except Exception as e:                                      
                self._fail(tts_groq.GroqError("net", repr(e)))
                return
            self._put(audio)

    def _fail(self, err) -> None:
        self.failed = True
        self._put(err)

    def _put(self, result) -> None:
        if not (self._off.is_set() or self._stopped.is_set()):
            self._q.put(result)

    def get(self, stopped, first_by=None):
        end = None if first_by is None else time.monotonic() + first_by
        while not stopped.is_set():
            try:
                return self._q.get(timeout=0.05)
            except queue.Empty:
                if end is not None and time.monotonic() >= end\
                        and not self.responding.is_set():
                    return _TIMEOUT
        return None


def _kill_now(proc) -> None:
    from . import cancel
    cancel._kill(proc)
