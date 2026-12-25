
                                                                      
STATUSES = ("idle", "listening", "transcribing", "deciding", "acting",
            "speaking", "awaiting_choice", "suggestion", "done", "error",
            "offline")

                                                         
DERIVED = ("confirm", "blocked", "unproven", "stale")

UNKNOWN_STATUS = "offline"

                                                                           
BUSY = ("transcribing", "deciding", "acting")


def _pill(kind, glyph, token, border="keyline", word_token="ink",
          when="always"):
    return {"kind": kind, "glyph": glyph, "token": token, "border": border,
            "word_token": word_token, "when": when}


_NEEDS = _pill("needsYou", "warning", "needsYou", "needsYou", "needsYou")

                                                                  
CAUSES = {
    "jev_down": "status.cause.model", "brain_down": "status.cause.model",
    "stt_down": "status.cause.speech", "ground_down": "status.cause.screen",
    "ground_failed": "status.cause.screen", "timeout": "status.cause.timeout",
    "busy": "status.cause.busy", "tool_failed": "status.cause.tool",
    "budget_exceeded": "status.cause.budget",
    "key_missing": "status.cause.key", "region_denied": "status.cause.region",
    "restarted": "status.cause.restart", "stale_prompt": "status.cause.stale",
}


def _row(word, tone, glyph, mark_token, creature, creature_token="ember",
         buddy="hidden", pill=None, short=None, causes=None):
    return {"word": word, "short": short or word, "tone": tone,
            "glyph": glyph, "mark_token": mark_token, "creature": creature,
            "creature_token": creature_token, "buddy": buddy, "pill": pill,
            "causes": causes or {}}


ROWS = {
    "idle": _row("status.idle", "muted", "bar-idle", "ink", "idle"),
    "listening": _row("status.listening", "ember", "bar-listening", "ember",
                      "listening", buddy="waveform",
                      pill=_pill("listening", "waveform", "ember")),
    "transcribing": _row("status.transcribing", "ember", "bar-thinking",
                         "ember", "transcribing", buddy="spinner",
                         short="status.transcribing.short",
                         pill=_pill("thinking", "arc", "ember")),
    "deciding": _row("status.deciding", "ember", "bar-thinking", "ember",
                     "thinking", buddy="spinner",
                     pill=_pill("thinking", "arc", "ember")),
    "acting": _row("status.acting", "ember", "bar-acting", "ember", "acting",
                   buddy="spinner", pill=_pill("acting", "act", "ember")),
    "speaking": _row("status.speaking", "ember", "bar-thinking", "ember",
                     "speaking", buddy="triangle",
                     pill=_pill("speaking", "triangle", "ember")),
    "awaiting_choice": _row("status.awaiting_choice", "needsYou",
                            "bar-needs-you", "needsYou", "awaiting_choice",
                            creature_token="needsYou",
                            buddy="triangleNeedsYou", pill=_NEEDS),
    "suggestion": _row("status.suggestion", "ember", "bar-idle", "accent",
                       "suggestion"),
    "done": _row("status.done", "ok", "bar-idle", "ink", "done",
                 pill=_pill("done", "check", "ok", when="rated")),
    "error": _row("status.error", "fail", "bar-error", "fail", "error",
                  creature_token="fail", causes=CAUSES,
                  pill=_pill("error", "cross", "fail", "fail", "fail")),
    "offline": _row("status.offline", "muted", "bar-offline", "inkMuted",
                    "offline", creature_token="inkMuted"),
                                                              
    "confirm": _row("status.awaiting_choice", "needsYou", "bar-needs-you",
                    "needsYou", "awaiting_choice",
                    creature_token="needsYou", pill=_NEEDS),
                                                  
    "blocked": _row("ui.pill.blocked", "needsYou", "bar-needs-you",
                    "needsYou", "done", pill=_NEEDS),
    "unproven": _row("ui.pill.unproven", "needsYou", "bar-needs-you",
                     "needsYou", "done", pill=_NEEDS),
                                                       
    "stale": _row("state.reconnecting", "muted", "bar-offline", "inkMuted",
                  "offline", creature_token="inkMuted"),
}


def row(status: str) -> dict:
    return ROWS[status if status in STATUSES else UNKNOWN_STATUS]
