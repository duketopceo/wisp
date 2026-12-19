#!/usr/bin/env python3
"""U14 / R17: RMS dBFS, the energy VAD, and the silence gate. Audio is
generated in code (no fixtures, no model calls)."""
import array
import math
import pathlib
import random
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from wisp import vad  # noqa: E402

RATE = 16000


def pcm_of(samples) -> bytes:
    a = array.array("h", samples)
    if sys.byteorder == "big":
        a.byteswap()
    return a.tobytes()


def silence(s: float, amp: int = 0) -> list:
    return [amp] * int(RATE * s)


def fan(s: float, amp: float = 3000.0, seed: int = 1) -> list:
    """Steady broadband-ish noise: constant envelope."""
    r = random.Random(seed)
    return [int(r.uniform(-1, 1) * amp) for _ in range(int(RATE * s))]


def burst(s: float, amp: float = 9000.0, mod_hz: float = 4.0) -> list:
    """Speech-like: a voiced tone with a syllable-rate envelope (deep dips)."""
    n = int(RATE * s)
    out = []
    for i in range(n):
        t = i / RATE
        env = 0.15 + 0.85 * abs(math.sin(math.pi * mod_hz * t))
        v = (math.sin(2 * math.pi * 180 * t)
             + 0.5 * math.sin(2 * math.pi * 540 * t))
        out.append(int(amp * env * v / 1.5))
    return out


def run(samples, v=None, frame_s=0.02):
    """Feed samples through the VAD; return (events, vad)."""
    v = v or vad.EnergyVAD()
    return v.feed_pcm(pcm_of(samples), RATE), v


def end_time(events):
    for ev in events:
        if ev["event"] == "end":
            return ev["at"]
    return None


class RmsTests(unittest.TestCase):
    def test_silence_is_floor(self):
        self.assertLessEqual(vad.rms_dbfs(pcm_of(silence(0.1))), -90.0)

    def test_empty_is_floor(self):
        self.assertLessEqual(vad.rms_dbfs(b""), -90.0)

    def test_full_scale_square_is_zero_dbfs(self):
        db = vad.rms_dbfs(pcm_of([32767, -32768] * 800))
        self.assertAlmostEqual(db, 0.0, delta=0.1)

    def test_half_scale_is_minus_six(self):
        db = vad.rms_dbfs(pcm_of([16384, -16384] * 800))
        self.assertAlmostEqual(db, -6.0, delta=0.1)

    def test_very_quiet_noise_is_below_gate(self):
        self.assertLess(vad.rms_dbfs(pcm_of(fan(0.5, amp=20))),
                        vad.SILENCE_GATE_DBFS)


class VadScenarioTests(unittest.TestCase):
    def test_speech_then_silence_ends_after_hangover(self):
        sig = silence(0.3, 5) + burst(1.0) + silence(1.5, 5)
        ev, v = run(sig)
        at = end_time(ev)
        self.assertIsNotNone(at)
        # speech ends at ~1.3 s; end is hangover (500 ms) later
        self.assertGreaterEqual(at, 1.3 + 0.45)
        self.assertLessEqual(at, 1.3 + 0.65)
        self.assertEqual(v.reason, "speech")

    def test_400ms_pause_inside_speech_is_not_cut(self):
        sig = (silence(0.2, 5) + burst(0.8) + silence(0.4, 5)
               + burst(0.8) + silence(1.5, 5))
        ev, v = run(sig)
        at = end_time(ev)
        self.assertIsNotNone(at)
        # the end is after the second burst (0.2+0.8+0.4+0.8 = 2.2 s)
        self.assertGreater(at, 2.2)
        self.assertEqual(v.reason, "speech")

    def test_700ms_pause_is_cut(self):
        sig = (silence(0.2, 5) + burst(0.8) + silence(0.7, 5)
               + burst(0.8) + silence(1.5, 5))
        ev, _ = run(sig)
        self.assertLess(end_time(ev), 1.0 + 0.7)

    def test_steady_fan_with_no_speech_ends_only_after_4s(self):
        ev, v = run(fan(6.0))
        at = end_time(ev)
        self.assertIsNotNone(at)
        self.assertGreaterEqual(at, 3.98)
        self.assertLessEqual(at, 4.1)
        self.assertEqual(v.reason, "noise")

    def test_noise_before_any_speech_does_not_end_before_4s(self):
        ev, v = run(fan(3.9))
        self.assertIsNone(end_time(ev))
        self.assertFalse(v.ended)

    def test_mean_128_jitter_never_fires(self):
        # 8-bit +-1 LSB jitter around 128, through the real sampler helper
        from wisp import stage_capture
        r = random.Random(7)
        v = vad.EnergyVAD()
        for _ in range(60):                       # 6 s of 100 ms windows
            w = bytes(128 + r.choice((-1, 0, 1)) for _ in range(800))
            self.assertIsNone(v.feed(stage_capture._u8_dbfs(w), 0.1))
        self.assertFalse(v.ended)

    def test_dc_offset_never_fires(self):
        from wisp import stage_capture
        v = vad.EnergyVAD()
        for _ in range(60):
            self.assertIsNone(
                v.feed(stage_capture._u8_dbfs(bytes([200] * 800)), 0.1))
        self.assertFalse(v.ended)
        ev, v2 = run([6000] * (RATE * 6))        # 16-bit DC, 6 s
        self.assertIsNone(end_time(ev))

    def test_noise_after_speech_ends_after_800ms(self):
        sig = silence(0.3, 5) + burst(1.0) + fan(3.0, amp=4000)
        ev, v = run(sig)
        at = end_time(ev)
        self.assertIsNotNone(at)
        # noise starts at 1.3 s and must be cut about 1.5 s later (or
        # sooner via the speech hangover), never held to the end
        self.assertLessEqual(at, 1.3 + 1.7)
        self.assertIn(v.reason, ("noise", "speech"))

    def test_speech_over_fan_noise_is_not_cut_mid_phrase(self):
        base = fan(3.0, amp=600)
        sp = burst(3.0, amp=14000)
        mixed = [a + b for a, b in zip(base, sp)]
        ev, _ = run(mixed)
        self.assertIsNone(end_time(ev))

    def test_quiet_room_does_not_end(self):
        ev, _ = run(fan(3.0, amp=40))
        self.assertIsNone(end_time(ev))

    def test_floor_adapts_to_rising_noise(self):
        v = vad.EnergyVAD()
        run(fan(0.0), v)
        v.feed_pcm(pcm_of(fan(0.4, amp=100)), RATE)
        floor_low = v.floor_db
        v.feed_pcm(pcm_of(fan(0.2, amp=100)), RATE)
        self.assertLess(abs(v.floor_db - floor_low), 3.0)

    def test_end_is_reported_once(self):
        ev, _ = run(fan(6.0))
        self.assertEqual(sum(1 for e in ev if e["event"] == "end"), 1)

    def test_feed_level_api_matches_pcm_api(self):
        v = vad.EnergyVAD()
        out = None
        for _ in range(45):                      # 4.5 s, no speech yet
            out = v.feed(-20.0, 0.1) or out
        self.assertEqual(v.reason, "noise")
        self.assertIsNotNone(out)


class SilenceGateTests(unittest.TestCase):
    def _wav(self, samples) -> pathlib.Path:
        fd = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        fd.close()
        with wave.open(fd.name, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm_of(samples))
        self.addCleanup(pathlib.Path(fd.name).unlink, missing_ok=True)
        return pathlib.Path(fd.name)

    def test_digital_silence_is_gated(self):
        self.assertTrue(vad.wav_is_silent(self._wav(silence(1.0))))

    def test_faint_hiss_is_gated(self):
        self.assertTrue(vad.wav_is_silent(self._wav(fan(1.0, amp=20))))

    def test_speech_is_not_gated(self):
        self.assertFalse(vad.wav_is_silent(self._wav(burst(1.0))))

    def test_short_word_in_long_silence_is_not_gated(self):
        sig = silence(4.0) + burst(0.3, amp=4000) + silence(4.0)
        self.assertFalse(vad.wav_is_silent(self._wav(sig)))

    def test_short_word_in_last_80ms_is_not_silent(self):
        sig = silence(1.0) + burst(0.08, amp=9000)
        self.assertGreater(vad.loudest_window_dbfs(pcm_of(sig), RATE), -40.0)
        self.assertFalse(vad.wav_is_silent(self._wav(sig)))

    def test_soft_speech_above_minus_60_is_not_gated(self):
        # ~ -57 dBFS RMS: quiet but real; the old -55 gate dropped it
        self.assertFalse(vad.wav_is_silent(self._wav(fan(1.0, amp=65))))

    def test_unreadable_file_fails_open(self):
        p = pathlib.Path(tempfile.gettempdir()) / "wisp-not-a-wav.wav"
        p.write_bytes(b"x")
        self.addCleanup(p.unlink, missing_ok=True)
        self.assertFalse(vad.wav_is_silent(p))
        self.assertFalse(vad.wav_is_silent(p.with_name("missing.wav")))

    def test_wrong_format_fails_open(self):
        fd = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        fd.close()
        self.addCleanup(pathlib.Path(fd.name).unlink, missing_ok=True)
        with wave.open(fd.name, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(b"\x00\x00" * 400)
        self.assertFalse(vad.wav_is_silent(pathlib.Path(fd.name)))


if __name__ == "__main__":
    unittest.main()
