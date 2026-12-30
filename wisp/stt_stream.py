from __future__ import annotations

import array
from contextlib import suppress
import math
import os
import pathlib
import struct
import sys
import tempfile
import threading
import time

RATE = 16000
SAMPLE_BYTES = 2
BPS = RATE * SAMPLE_BYTES                                     
CHUNK_S = 6.0                                                          
SEARCH_S = 2.0                                                             
FRAME_S = 0.1                                                          
MIN_RMS = 60.0                                                              
MIN_TAIL_S = 0.3                                                            
JOIN_S = 25.0                                                          
ABORT_JOIN_S = 0.25                                                         
EARLY_SPEECH_S = 4.0
EARLY_SILENCE_S = 0.4
EARLY_DEADLINE_S = 0.9
EARLY_READ_S = 0.5

_STREAMS: dict[str, "Streamer"] = {}


def data_offset(head: bytes) -> int | None:
    if len(head) < 44 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    pos = 12
    fmt_ok = False
    while pos + 8 <= len(head):
        cid, size = head[pos:pos + 4], struct.unpack("<I", head[pos + 4:pos + 8])[0]
        if cid == b"fmt " and pos + 24 <= len(head):
            tag, ch, rate = struct.unpack("<HHI", head[pos + 8:pos + 16])
            bits = struct.unpack("<H", head[pos + 22:pos + 24])[0]
            fmt_ok = (tag == 1 and ch == 1 and rate == RATE and bits == 16)
        elif cid == b"data":
            return pos + 8 if fmt_ok else None
        pos += 8 + size + (size & 1)
    return None


def wav_bytes(pcm: bytes) -> bytes:
    n = len(pcm)
    return (b"RIFF" + struct.pack("<I", 36 + n) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, RATE, BPS, SAMPLE_BYTES, 16)
            + b"data" + struct.pack("<I", n) + pcm)


def _rms(pcm: bytes) -> float:
    n = len(pcm) // SAMPLE_BYTES
    if not n:
        return 0.0
    a = array.array("h")
    a.frombytes(pcm[:n * SAMPLE_BYTES])
    if sys.byteorder != "little":
        a.byteswap()
    return math.sqrt(sum(x * x for x in a) / n)


def quiet_cut(pcm: bytes, lo_s: float, hi_s: float) -> int:
    frame = int(RATE * FRAME_S) * SAMPLE_BYTES
    best, best_at = None, int(lo_s * BPS) // 2 * 2
    start = int(lo_s * BPS) // frame * frame
    end = min(int(hi_s * BPS), len(pcm) - frame)
    for at in range(start, max(end, start) + 1, frame):
        e = _rms(pcm[at:at + frame])
        if best is None or e < best:
            best, best_at = e, at + frame // 2
    return best_at // 2 * 2


class Streamer:

    def __init__(self, path, proc=None, transcribe_fn=None,
                 chunk_s: float = CHUNK_S, tick_s: float = 0.2,
                 journal=None, early_match=None, on_early=None,
                 early_speech_s: float = EARLY_SPEECH_S,
                 early_silence_s: float = EARLY_SILENCE_S,
                 early_deadline_s: float = EARLY_DEADLINE_S):
        self.path = pathlib.Path(path)
        self.proc = proc                                                
        self._fn = transcribe_fn
        self.chunk_s = chunk_s
        self.tick_s = tick_s
        self.texts: list[str] = []                                       
        self.langs: list = []                                          
        self.cut = 0                                                     
        self.journal = journal                                             
        self.failed = False
        self.enabled = True
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.early_match = early_match
        self.on_early = on_early
        self.early_speech_s = early_speech_s
        self.early_silence_s = early_silence_s
        self.early_deadline_s = early_deadline_s
        self.early_calls = 0
        self._off: int | None = None
        self._early_lock = threading.Lock()
        self._early_text: str | None = None
        self._early_pos = 0
        self._early_attempted = False
        self._early_cancelled = False
        self._early_fired = False
        self._early_language = ""
        self.early_error: str | None = None

    def start(self) -> "Streamer":
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

                                                                    
    def _transcribe(self, pcm: bytes) -> str:
        if _rms(pcm) < MIN_RMS:
            return ""                                               
        fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="wisp-chunk-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(wav_bytes(pcm))
            got = self._fn(pathlib.Path(tmp)) or ""
            lang = getattr(got, "language", "")
            if lang:
                self.langs.append((len(got.split()), lang))
            return got
        finally:
            pathlib.Path(tmp).unlink(missing_ok=True)

    def _setup(self) -> int | None:
        if self._fn is None:
            from . import config, stage_capture
            cfg = config.load_config()
            stt = config.stt_settings(cfg)
            on = str(stt.get("streaming", "true")).strip().lower()
            if stt["provider"] != "openai" or on in ("false", "0", "no", "off"):
                return None
            self._fn = lambda p: stage_capture._transcribe_openai(p, stt, cfg)
        for _ in range(50):                                             
            try:
                off = data_offset(self.path.read_bytes()[:4096])
            except OSError:
                off = None
            if off is not None:
                return off
            if self._stopped():
                return None
            time.sleep(0.05)
        return None

    def _stopped(self) -> bool:
        return self._stop.is_set() or (self.proc is not None
                                       and self.proc.poll() is not None)

    def _run(self) -> None:
        try:
            off = self._setup()
            if off is None:
                self.enabled = False
                return
            self._off = off
            need = int((self.chunk_s + SEARCH_S) * BPS)
            while not self._stopped():
                time.sleep(self.tick_s)
                if self._stopped():
                    break
                if (self.early_match is not None and self.cut == 0
                        and self._early_active()):
                    self._early_tick(off)
                    if self._stopped():
                        break
                try:
                    with self.path.open("rb") as f:
                        f.seek(off + self.cut)
                        pcm = f.read(need)
                except OSError:
                    continue
                if len(pcm) < need:
                    continue
                at = quiet_cut(pcm, self.chunk_s - 1.0,
                               self.chunk_s + SEARCH_S - 0.5)
                if self._stopped():
                    break
                self.texts.append(self._transcribe(pcm[:at]))
                self.cut += at
                if self.journal is not None:
                    self.journal.add(self.texts[-1])                    
        except Exception:
            self.failed = True

                                                                    
    def _early_active(self) -> bool:
        with self._early_lock:
            if self._early_cancelled or self._early_fired:
                return False
            return not (self._early_attempted and self._early_text is None)

    def _early_tick(self, off: int) -> None:
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        avail = size - off
        if avail <= 0:
            return
        limit = int((self.early_speech_s + self.early_deadline_s
                     + EARLY_READ_S) * BPS)
        try:
            with self.path.open("rb") as f:
                f.seek(off)
                pcm = f.read(min(avail, limit))
        except OSError:
            return
        frame = int(RATE * FRAME_S) * SAMPLE_BYTES
        nframes = len(pcm) // frame
        if nframes <= 0:
            return
        levels = [_rms(pcm[i * frame:(i + 1) * frame])
                  for i in range(nframes)]
        with self._early_lock:
            if self._early_cancelled or self._early_fired:
                return
            text = self._early_text
            attempted = self._early_attempted
            pos = self._early_pos
        if text is not None:
            first = pos // frame
            if any(lv >= MIN_RMS for lv in levels[first:]):
                with self._early_lock:
                    self._early_text = None
                    self._early_cancelled = True
                return
            last_voice = max((i for i, lv in enumerate(levels)
                              if lv >= MIN_RMS), default=-1)
            tail_s = ((nframes - 1 - last_voice) * FRAME_S
                      if last_voice >= 0 else nframes * FRAME_S)
            if tail_s < self.early_deadline_s:
                return
            with self._early_lock:
                if self._early_text is None or self._early_fired:
                    return
                self._early_fired = True
            if self.on_early is not None:
                try:
                    self.on_early(self, text)
                except Exception as e:
                    with self._early_lock:
                        self.early_error = str(e)
                        self._early_text = None
                        self._early_cancelled = True
            return
        if attempted:
            return
        voiced = [i for i, lv in enumerate(levels) if lv >= MIN_RMS]
        if not voiced:
            return
        if len(voiced) * FRAME_S > self.early_speech_s:
            with self._early_lock:
                self._early_cancelled = True
            return
        tail_s = (nframes - 1 - voiced[-1]) * FRAME_S
        if tail_s < self.early_silence_s:
            return
        prefix = pcm[:nframes * frame]
        self.early_calls += 1
        try:
            raw = self._transcribe(prefix)
        except Exception as e:
            with self._early_lock:
                self._early_attempted = True
                self.early_error = str(e)
            return
        heard = getattr(raw, "language", "")
        with self._early_lock:
            self._early_attempted = True
        if self._stopped():
            return
        said = " ".join(str(raw or "").split())
        if not said or self.early_match is None:
            return
        try:
            hit = self.early_match(said)
        except Exception as e:
            self.early_error = str(e)
            hit = None
        if not hit:
            return
        with self._early_lock:
            if self._early_cancelled or self._early_fired or self._stopped():
                return
            self._early_text = said
            self._early_pos = len(prefix)
            self._early_language = heard if isinstance(heard, str) else ""

    @property
    def early_language(self) -> str:
        with self._early_lock:
            return self._early_language

    def _new_speech(self, off: int, pos: int) -> bool | None:
        try:
            with self.path.open("rb") as f:
                f.seek(off + pos)
                data = f.read()
        except OSError:
            return None
        frame = int(RATE * FRAME_S) * SAMPLE_BYTES
        for start in range(0, len(data) - frame + 1, frame):
            if _rms(data[start:start + frame]) >= MIN_RMS:
                return True
        rem = data[(len(data) // frame) * frame:]
        return len(rem) >= SAMPLE_BYTES and _rms(rem) >= MIN_RMS

    def take_early(self) -> str | None:
        with self._early_lock:
            text = self._early_text
            pos = self._early_pos
            if not text or self._early_cancelled:
                return None
        off = self._off
        if off is None or self._new_speech(off, pos) is not False:
            with self._early_lock:
                self._early_text = None
                self._early_language = ""
                self._early_cancelled = True
            return None
        with self._early_lock:
            if self._early_text != text or self._early_cancelled:
                return None
            self._early_text = None
            return text

    def abort(self) -> None:
        with suppress(Exception):
            self._stop.set()
        with suppress(Exception):
            if self._thread is not None:
                self._thread.join(timeout=ABORT_JOIN_S)

    def finish(self) -> str | None:
        try:
            return self._finish()
        finally:
            if self.journal is not None:
                self.journal.done()                                        

    def _finish(self) -> str | None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(timeout=JOIN_S)
            if t.is_alive():
                return None
        if self.failed or not self.enabled or not self.texts:
            return None                                                     
        try:
            data = self.path.read_bytes()
        except OSError:
            return None
        off = data_offset(data[:4096])
        if off is None:
            return None
        tail = data[off + self.cut:]
        tail = tail[:len(tail) // SAMPLE_BYTES * SAMPLE_BYTES]
        parts = list(self.texts)
        if len(tail) >= int(MIN_TAIL_S * BPS):
            try:
                parts.append(self._transcribe(tail))
            except Exception:
                return None
        text = " ".join(" ".join(p for p in parts if p).split())
        if not self.langs:
            return text
        from . import lang as _lang
                                                                      
                                
        return _lang.Transcript(text, max(self.langs)[1])


def begin(path, proc, early_match=None, on_early=None) -> "Streamer":
    _STREAMS.clear()
    journal = None
    try:
        from . import config, dictate_history
        journal = dictate_history.Journal(config.load_config())
        journal.start()                                                
    except Exception:
        journal = None
    s = Streamer(path, proc, journal=journal,
                 early_match=early_match, on_early=on_early)
    _STREAMS[str(path)] = s
    try:
        return s.start()
    except BaseException:
        with suppress(Exception):
            discard(path)
        raise


def claim(path) -> "Streamer | None":
    return _STREAMS.pop(str(path), None)


def discard(path) -> None:
    stream = claim(path)
    if stream is not None:
        stream.abort()
