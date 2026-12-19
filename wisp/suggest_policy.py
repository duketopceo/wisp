from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterable

EARLIEST_LOCAL_HOUR = 6
DISMISSAL_STREAK_LIMIT = 3
PAUSE_DAYS = 7


def _parse_day(d: str | date | datetime | None) -> date | None:
    if d is None or d == "":
        return None
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    try:
        return date.fromisoformat(str(d).strip()[:10])
    except ValueError:
        return None


def format_declined_reasons_prompt(
    declined_reasons: Iterable[str | dict] | None,
) -> str:
    if not declined_reasons:
        return ""
    cleaned: list[str] = []
    for item in declined_reasons:
        if isinstance(item, dict):
            title = str(item.get("title") or "").strip()
            reason = str(
                item.get("reason") or item.get("declined_reason") or ""
            ).strip()
            entry = f"{title}: {reason}" if (title and reason) else (reason or title)
        else:
            entry = str(item or "").strip()
        if entry and entry not in cleaned:
            cleaned.append(entry)
    if not cleaned:
        return ""
    bullets = "\n".join(f"- {r}" for r in cleaned)
    return (
        "Previously declined suggestions (do not suggest similar workflows):\n"
        f"{bullets}"
    )


def evaluate_suggestion_etiquette(
    local_hour: int | None = None,
    in_call: bool = False,
    screen_sharing: bool = False,
    fullscreen: bool = False,
    dismissal_streak_days: int = 0,
    paused_until_day: str | date | None = None,
    current_day: str | date | None = None,
    declined_reasons: Iterable[str | dict] | None = None,
) -> dict:
                                                                        
                                                        
    now = datetime.now()
    if local_hour is None:
        local_hour = now.hour
    cur = _parse_day(current_day) or now.date()
    paused_until = _parse_day(paused_until_day)
    prompt_addon = format_declined_reasons_prompt(declined_reasons)

                         
    if paused_until is not None and cur < paused_until:
        return {
            "allow": False,
            "allowed": False,
            "action": "pause",
            "reason": "paused_backoff",
            "paused_until_day": paused_until.isoformat(),
            "declined_prompt": prompt_addon,
        }

                                                                        
    pause_just_expired = paused_until is not None and cur == paused_until
    if int(dismissal_streak_days or 0) >= DISMISSAL_STREAK_LIMIT and not pause_just_expired:
        until = (cur + timedelta(days=PAUSE_DAYS)).isoformat()
        return {
            "allow": False,
            "allowed": False,
            "action": "pause",
            "reason": "dismissal_streak",
            "paused_until_day": until,
            "declined_prompt": prompt_addon,
        }

                                                                             
    active_pause_str = None

    if int(local_hour) < EARLIEST_LOCAL_HOUR:
        return {
            "allow": False,
            "allowed": False,
            "action": "block",
            "reason": "before_6am",
            "paused_until_day": active_pause_str,
            "declined_prompt": prompt_addon,
        }

    if in_call:
        return {
            "allow": False,
            "allowed": False,
            "action": "hold",
            "reason": "in_call",
            "paused_until_day": active_pause_str,
            "declined_prompt": prompt_addon,
        }
    if screen_sharing:
        return {
            "allow": False,
            "allowed": False,
            "action": "hold",
            "reason": "screen_sharing",
            "paused_until_day": active_pause_str,
            "declined_prompt": prompt_addon,
        }
    if fullscreen:
        return {
            "allow": False,
            "allowed": False,
            "action": "hold",
            "reason": "fullscreen",
            "paused_until_day": active_pause_str,
            "declined_prompt": prompt_addon,
        }

    return {
        "allow": True,
        "allowed": True,
        "action": "allow",
        "reason": "ok",
        "paused_until_day": active_pause_str,
        "declined_prompt": prompt_addon,
    }
