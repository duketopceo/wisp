import json
import socket
import urllib.error

from . import copy as _copy

CODES = ("jev_down", "brain_down", "stt_down", "ground_down",
         "ground_failed", "timeout", "cancelled", "busy", "stale_prompt",
         "restarted", "tool_failed", "budget_exceeded", "key_missing", "region_denied", "internal")

                                                                     
_HUMAN = {c: _copy.error_message(c) for c in CODES}


def human(code: str) -> str:
    return _HUMAN.get(code, _HUMAN["internal"])


class WispError(RuntimeError):

    def __init__(self, code: str, detail: str = "",
                 public: str | None = None):
        if code not in CODES:
            raise ValueError(f"unknown error code {code!r}")
        self.code = code
        self.detail = detail
        self.public = public or human(code)
        super().__init__(detail or self.public)


def _unwrap(exc):
    return exc.reason if isinstance(exc, urllib.error.URLError)\
        and not isinstance(exc, urllib.error.HTTPError)\
        and isinstance(exc.reason, BaseException) else exc


def is_timeout(exc) -> bool:
    return isinstance(_unwrap(exc), (socket.timeout, TimeoutError))


def is_connection_failure(exc) -> bool:
    return isinstance(_unwrap(exc),
                      (ConnectionRefusedError, ConnectionResetError,
                       ConnectionAbortedError, BrokenPipeError))\
        or type(_unwrap(exc)).__name__ in ("RemoteDisconnected",
                                           "IncompleteRead")


def classify(exc: BaseException, endpoint_code: str) -> WispError:
    if isinstance(exc, WispError):
        return exc
    detail = str(exc) or type(exc).__name__
    if is_timeout(exc):
        return WispError("timeout", detail)
    if isinstance(exc, (urllib.error.URLError, OSError,
                        json.JSONDecodeError, UnicodeDecodeError))\
            or is_connection_failure(exc):
        return WispError(endpoint_code, detail)
    return WispError("internal", f"{type(exc).__name__}: {detail}")
