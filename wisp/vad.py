"""Energy VAD and the silence gate (R17). Stdlib only.

Two jobs, both pure and testable with generated audio:

* `rms_dbfs` / `wav_is_silent`: a clip whose loudest 100 ms is below
  SILENCE_GATE_DBFS (-60) carries no speech, so cloud STT is skipped. Any
  read problem fails open (the clip is transcribed as before).
* `EnergyVAD`: speech is energy above an adaptive noise floor. An utterance
  ends after a 500 ms hangover with no speech, so a 400 ms pause inside a
  sentence is kept. Steady noise (a fan) holds the old fixed-threshold
  endpoint open forever; here 1.5 s of loud but unchanging energy ends it,
  but only after speech was heard in the take or after NOISE_NO_SPEECH_S of
  capture with none, so noise never cuts a take off before the user speaks.

Samples are 16-bit little-endian PCM. `array` is used instead of `audioop`,
which Python 3.13 removed.
"""
from __future__ import annotations

import array
import math
import sys
import wave
from pathlib import Path

FLOOR_DB = -90.0              # what digital silence reports
SILENCE_GATE_DBFS = -60.0     # below this, nothing was said
HANGOVER_S = 0.5              # speech stays open this long after the last frame
NOISE_HOLD_S = 1.5            # steady loud energy this long is noise
NOISE_NO_SPEECH_S = 4.0       # no speech yet: noise may only end the take after this
STEADY_SPREAD_DB = 2.0        # max-min over the hold window that counts steady
ACTIVE_DBFS = -45.0           # steady energy must be louder than this to be noise
SPEECH_MARGIN_DB = 9.0        # speech = this far above the noise floor
FLOOR_FALL_S = 0.2            # noise floor follows quiet down quickly
FLOOR_RISE_S = 2.0            # and creeps up slowly
FRAME_S = 0.02
GATE_WINDOW_S = 0.1
_FULL_SCALE = 32768.0


def _samples(pcm: bytes) -> array.array:
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return a


def rms_dbfs(pcm: bytes) -> float:
    """RMS level of 16-bit mono PCM in dBFS, FLOOR_DB for empty/silent."""
    a = _samples(pcm)
    if not a:
        return FLOOR_DB
    n = len(a)
    mean = sum(a) / n            # remove DC: an offset is not sound
    ms = sum((x - mean) ** 2 for x in a) / n
    if ms <= 0:
        return FLOOR_DB
    return max(FLOOR_DB, 10.0 * math.log10(ms / (_FULL_SCALE ** 2)))


def loudest_window_dbfs(pcm: bytes, rate: int,
                        window_s: float = GATE_WINDOW_S) -> float:
    """Level of the loudest 100 ms window: a short word in a long quiet
    clip is not mistaken for silence by whole-clip averaging."""
    win = max(2, int(rate * window_s) * 2)
    best = FLOOR_DB
    # step through every window including the partial tail
    for at in range(0, len(pcm), win):
        best = max(best, rms_dbfs(pcm[at:at + win]))
    return best


def wav_is_silent(path, gate_db: float = SILENCE_GATE_DBFS) -> bool:
    """True when the clip is below the gate. Fails open (False) on any
    unreadable or unexpected file so a bad read never drops real speech."""
    try:
        with wave.open(str(Path(path)), "rb") as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2:
                return False
            rate = w.getframerate()
            pcm = w.readframes(w.getnframes())
    except (OSError, EOFError, wave.Error, ValueError):
        return False
    if not pcm:
        return False
    return loudest_window_dbfs(pcm, rate) < gate_db


class EnergyVAD:
    """Adaptive-floor energy VAD with a hangover and a steady-noise escape.

    `feed(dbfs, dt, now=None)` takes one level reading covering `dt`
    seconds and returns an end event dict once, else None. `feed_pcm`
    slices PCM into 20 ms frames and returns every event. After an end,
    `reason` is "speech" (hangover elapsed) or "noise" (steady energy)."""

    def __init__(self, hangover_s: float = HANGOVER_S,
                 noise_hold_s: float = NOISE_HOLD_S):
        self.hangover_s = hangover_s
        self.noise_hold_s = noise_hold_s
        self.floor_db: float | None = None
        self.t = 0.0
        self.speaking = False
        self.heard_speech = False
        self.ended = False
        self.reason = ""
        self._quiet_s = 0.0
        self._recent: list[tuple[float, float]] = []   # (t_end, dbfs)

    def _track_floor(self, db: float, dt: float) -> None:
        if self.floor_db is None:
            self.floor_db = db
            return
        tau = FLOOR_FALL_S if db < self.floor_db else FLOOR_RISE_S
        self.floor_db += (db - self.floor_db) * (1.0 - math.exp(-dt / tau))

    def _steady_noise(self) -> bool:
        # needs a full hold window of history, all of it loud and flat
        if not self._recent:
            return False
        if not (self.heard_speech or self.t >= NOISE_NO_SPEECH_S - 1e-6):
            return False
        span = self._recent[-1][0] - self._recent[0][0]
        if span < self.noise_hold_s - 1e-6:
            return False
        vals = [v for _, v in self._recent]
        if max(vals) - min(vals) > STEADY_SPREAD_DB:
            return False
        return sum(vals) / len(vals) >= ACTIVE_DBFS

    def feed(self, dbfs: float, dt: float):
        if self.ended or dt <= 0:
            return None
        self.t += dt
        self._recent.append((self.t, dbfs))
        # keep one reading older than the window so span reaches the hold
        cut = self.t - self.noise_hold_s
        while len(self._recent) > 2 and self._recent[1][0] <= cut:
            self._recent.pop(0)
        if self.floor_db is None:
            self._track_floor(dbfs, dt)
        is_speech = dbfs > self.floor_db + SPEECH_MARGIN_DB
        if is_speech:
            self.speaking = True
            self.heard_speech = True
            self._quiet_s = 0.0
        else:
            self._track_floor(dbfs, dt)      # floor is frozen during speech
            if self.speaking:
                self._quiet_s += dt
                if self._quiet_s >= self.hangover_s - 1e-6:
                    return self._end("speech")
        if self._steady_noise():
            return self._end("noise")
        return None

    def _end(self, reason: str):
        self.ended = True
        self.reason = reason
        return {"event": "end", "reason": reason, "at": round(self.t, 3)}

    def feed_pcm(self, pcm: bytes, rate: int) -> list[dict]:
        frame = max(2, int(rate * FRAME_S) * 2)
        events = []
        for at in range(0, len(pcm) - frame + 1, frame):
            ev = self.feed(rms_dbfs(pcm[at:at + frame]),
                           (frame // 2) / rate)
            if ev:
                events.append(ev)
        return events
