#!/usr/bin/env python3
import os
import pathlib
import sys

_SKIP = "personal-info scan skipped: no denylist set"


def _parse(text: str) -> list[str]:
    tokens = []
    for raw in text.splitlines():
        token = raw.strip()
        if token and token not in tokens:
            tokens.append(token)
    return tokens


def _fold_map(text: str) -> tuple[str, list[int]]:
    folded: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        piece = char.casefold()
        folded.append(piece)
        origin.extend([index] * len(piece))
    return "".join(folded), origin


def _redact(text: str, tokens: list[str]) -> str:
    out = text
    for token in tokens:
        if not token:
            continue
        needle = token.casefold()
        if not needle:
            continue
        while True:
            folded, origin = _fold_map(out)
            at = folded.find(needle)
            if at < 0:
                break
            start = origin[at]
            end = origin[at + len(needle) - 1] + 1
            out = out[:start] + "[redacted]" + out[end:]
    return out


def _load(redact_tokens: list[str]) -> tuple[str, list[str]]:
    file_spec = (os.environ.get("WISP_PERSONAL_DENYLIST_FILE") or "").strip()
    if file_spec:
        path = pathlib.Path(file_spec).expanduser()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            message = _redact(
                f"cannot read denylist file: {path}",
                sorted(redact_tokens, key=len, reverse=True))
            print(message, file=sys.stderr)
            return "fail", []
        return "scan", _parse(text)
    inline = os.environ.get("WISP_PERSONAL_DENYLIST")
    if inline is None or not inline.strip():
        print(_SKIP)
        return "skip", []
    return "scan", _parse(inline)


class _Incomplete(Exception):


    pass


def _text(path: pathlib.Path) -> str | None:
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
            if b"\x00" in chunk:
                return None
            rest = handle.read()
    except OSError as exc:
        raise _Incomplete(f"cannot read {path}: {exc.strerror}") from exc
    try:
        return (chunk + rest).decode("utf-8")
    except UnicodeError:
        return None


def _hits(root: pathlib.Path, tokens: list[str]) -> list[str]:
    needles = [token.casefold() for token in tokens if token]
    found = []
    if not needles:
        return found

    def on_error(exc: OSError) -> None:
        raise _Incomplete(f"cannot walk {exc.filename}: {exc.strerror}")

    for dirpath, _dirnames, filenames in os.walk(root, onerror=on_error):
        for name in filenames:
            if name == "LICENSE":
                continue
            path = pathlib.Path(dirpath) / name
            text = _text(path)
            if text is None:
                continue
            rel = path.relative_to(root).as_posix()
            for number, line in enumerate(text.splitlines(), 1):
                folded = line.casefold()
                if any(needle in folded for needle in needles):
                    found.append(f"{rel}:{number}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: personal_info_scan.py ROOT", file=sys.stderr)
        return 2
    inline = _parse(os.environ.get("WISP_PERSONAL_DENYLIST") or "")
    mode, tokens = _load(inline)
    if mode == "skip":
        return 0
    if mode == "fail":
        return 2
    root = pathlib.Path(argv[1])
    redact_with = sorted(
        dict.fromkeys(inline + tokens), key=len, reverse=True)
    if not root.is_dir():
        print(_redact(f"scan root is not a directory: {root}", redact_with),
              file=sys.stderr)
        return 2
    try:
        hits = _hits(root, tokens)
    except _Incomplete as exc:
        print(_redact(f"scan incomplete: {exc}", redact_with), file=sys.stderr)
        return 2
    for hit in hits:
        print(_redact(hit, redact_with))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
