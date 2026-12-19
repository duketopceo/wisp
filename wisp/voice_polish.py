import dataclasses
import json
import math
import re
import shutil
import subprocess
import threading
import time

HINT_MUTED = "Speaker is muted, so I copied the answer to your clipboard."
HINT_MUTED_NOCOPY = "Speaker is muted, so I could not speak this answer."
HINT_MIC = "Your mic was not available, so I used the default one."

_TRUE = ("true", "1", "yes", "on")


def _flag(cfg: dict, section: str, key: str, default: str) -> bool:
    v = ((cfg or {}).get(section, {}) or {}).get(key, default)
    return str(v).strip().lower() in _TRUE


def _run(argv, timeout=1.5, data=None):
    try:
        r = subprocess.run(argv, input=data, capture_output=True,
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout.decode(errors="replace")


def captions_on(cfg: dict) -> bool:
    return _flag(cfg, "voice", "captions", "true")


def voice_on(cfg: dict) -> bool:
    from . import speech
    return speech.voice_enabled(cfg)


def speaker_muted(runner=None) -> bool:
    run = runner or _run
    if shutil.which("wpctl") or runner:
        rc, out = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        if rc == 0 and out.strip():
            if "[MUTED]" in out:
                return True
            m = re.search(r"Volume:\s*([0-9.]+)", out)
            return bool(m) and float(m.group(1)) <= 0.0
    if shutil.which("pactl") or runner:
        rc, out = run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
        if rc == 0 and "yes" in out.lower():
            return True
    return False


def copy_to_clipboard(text: str, runner=None) -> bool:
    if not text:
        return False
    from . import dictate
    return dictate.copy_to_clipboard(text, timeout=2.0, runner=runner)


def duck_speaker(cfg: dict, runner=None) -> float | None:
    if not _flag(cfg, "audio", "duck_while_listening", "true"):
        return None
    run = runner or _run
    if not (shutil.which("wpctl") or runner):
        return None
    rc, out = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if rc != 0 or not out.strip() or "[MUTED]" in out:
        return None
    m = re.fullmatch(r"\s*Volume:\s*(\d+(?:\.\d+)?)\s*", out)
    if not m:
        return None
    vol = float(m.group(1))
    if not math.isfinite(vol) or vol <= 0.15:
        return None
    target = round(max(0.08, vol * 0.2), 2)
    rc, _ = run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{target:.2f}"])
    return vol if rc == 0 else None


def restore_speaker(prev_vol: float | None, runner=None) -> None:
    if prev_vol is None:
        return
    run = runner or _run
    if shutil.which("wpctl") or runner:
        run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@",
             f"{float(prev_vol):.2f}"])


@dataclasses.dataclass
class Delivery:
    cfg: dict
    muted: bool = False
    copied: bool = False
    hint: str = ""
    captions: bool = True

    def shown(self, text: str) -> str:
        if not text:
            return text
        if self.muted:
            return f"{text}\n{self.hint}" if self.hint else text
        return text if self.captions else ""

    def revealed(self, text: str) -> str:
        if self.muted:
            return self.shown(text)
        return text

    def finish(self, text: str, runner=None) -> None:
        if not self.muted:
            return
        self.copied = copy_to_clipboard(text, runner)
        self.hint = HINT_MUTED if self.copied else HINT_MUTED_NOCOPY


def voice_usable(cfg: dict) -> bool:
    from . import speech, tts_groq
    return tts_groq.available(cfg) or speech.local_usable(cfg)


def begin(cfg: dict, runner=None) -> Delivery:
    cfg = cfg if isinstance(cfg, dict) else {}
    if not voice_on(cfg):
        return Delivery(cfg=cfg, captions=True)
    if speaker_muted(runner):
        quiet = dict(cfg)
        quiet["voice"] = dict(cfg.get("voice", {}), enabled="false")
        return Delivery(cfg=quiet, muted=True, hint=HINT_MUTED)
    return Delivery(cfg=cfg,
                    captions=captions_on(cfg) or not voice_usable(cfg))


def mic_device(cfg: dict) -> str:
    return str(((cfg or {}).get("audio", {}) or {}).get("device", "")
               ).strip()


def spawn_recorder(cmd_for, spawn, *, device: str = "",
                   settle_s: float = 0.35, sleep=time.sleep,
                   before_retry=None):
    proc = spawn(cmd_for(device))
    if not device:
        return proc, False
    sleep(settle_s)
    if proc.poll() is None:
        return proc, False
    if before_retry is not None:
        before_retry()
    return spawn(cmd_for("")), True


_CALL_CLASS = re.compile(
    r"^(zoom|us\.zoom|teams|teams-for-linux|microsoft teams|webex|skype|"
    r"jitsi|slack huddle)", re.I)
_CALL_TITLE = re.compile(
    r"(^meet\s[-–]\s|google meet|zoom meeting|zoom workplace|"
    r"huddle with|\| microsoft teams|webex meeting)", re.I)
_SHARE_TITLE = re.compile(
    r"(is sharing your screen|you(?:'|’)re sharing|you are sharing|"
    r"sharing your screen|stop sharing|screen share)", re.I)


def call_state(runner=None) -> dict:
    run = runner or _run
    out = {"in_call": False, "screen_sharing": False}
    if not (shutil.which("hyprctl") or runner):
        return out
    rc, text = run(["hyprctl", "clients", "-j"], timeout=1.5)
    if rc != 0:
        return out
    try:
        clients = json.loads(text or "[]")
    except ValueError:
        return out
    for c in clients if isinstance(clients, list) else []:
        if not isinstance(c, dict):
            continue
        cls = str(c.get("class") or c.get("initialClass") or "")
        title = str(c.get("title") or "")
        if _CALL_CLASS.search(cls) or _CALL_TITLE.search(title):
            out["in_call"] = True
        if _SHARE_TITLE.search(title):
            out["screen_sharing"] = True
    return out


def quiet_enabled(cfg: dict) -> bool:
    return _flag(cfg, "quiet", "on_calls", "true")


def hold_reason(cfg: dict, runner=None, now=None) -> str:
    if not quiet_enabled(cfg):
        return ""
    from . import suggest_policy
    st = call_state(runner)
    v = suggest_policy.evaluate_suggestion_etiquette(
        local_hour=12, in_call=st["in_call"],
        screen_sharing=st["screen_sharing"])
    return "" if v["allow"] else str(v["reason"])


class HoldCache:

    def __init__(self, ttl: float = 5.0, clock=time.monotonic):
        self._ttl, self._clock = ttl, clock
        self._at = None
        self._val = ""
        self._on = None
        self._lock = threading.Lock()

    def get(self, cfg: dict, runner=None) -> str:
        with self._lock:
            now = self._clock()
            on = quiet_enabled(cfg)
            if on != self._on:                                             
                self._at, self._on = None, on
            if self._at is None or now - self._at >= self._ttl:
                try:
                    self._val = hold_reason(cfg, runner)
                except Exception:
                    self._val = ""
                self._at = now
            return self._val
