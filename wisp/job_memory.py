
from __future__ import annotations

from pathlib import Path

MEMORY_NAME = "memory.md"
MEMORY_MAX_CHARS = 2_000
MEMORY_TRIGGER = (
    "When this work spans many steps or has rules you must keep, save a "
    "memory file with memory_save: the goal in a line, every rule or "
    "correction the user gave in their words, what counts as done, and "
    "where progress lives. Keep it short — it points at detail rather "
    "than holding it. It is shown back to you before every step, so "
    "write it before the bulk of the work and update it when a rule or "
    "the plan changes. Save the whole file each time: it replaces what "
    "you had."
)


def job_dir(out_dir: str | Path) -> Path:
    p = Path(out_dir)
    return p.parent if p.name in ("out", "output") else p


def memory_path(out_dir: str | Path) -> Path:
    return job_dir(out_dir) / MEMORY_NAME


def read(out_dir: str | Path) -> str | None:
    try:
        text = memory_path(out_dir).read_text(encoding="utf-8")
    except OSError:
        return None
    text = text.strip()
    return text[:MEMORY_MAX_CHARS] if text else None


def write(out_dir: str | Path, text: str) -> bool:
    if not text or not text.strip():
        return False
    p = memory_path(out_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text.strip()[:MEMORY_MAX_CHARS], encoding="utf-8")
    except OSError:
        return False
    return True


def reminder(out_dir: str | Path) -> str | None:
    body = read(out_dir)
    if body is None:
        return None
    return (f"[job memory — as you last wrote it; update with "
            f"memory_save when a rule changes]\n{body}")
