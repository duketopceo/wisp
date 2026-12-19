#!/usr/bin/env python3
import json
import socket
import sys


def build(args: list):
    if args == ["interrupt"]:
        return {"cmd": "interrupt"}
    if len(args) == 2 and args[0] == "choice" and args[1].isdigit()\
            and int(args[1]) >= 1:
        return {"cmd": "choice", "pick": "", "index": int(args[1])}
    if len(args) == 2 and args[0] == "tap"\
            and args[1] in ("down", "up", "open"):
        return {"cmd": "tap", "phase": args[1]}
    return None


def main(argv: list) -> int:
    if len(argv) < 3 or argv[0] != "--sock":
        return 2
    cmd = build(argv[2:])
    if cmd is None:
        return 2
    if not hasattr(socket, "AF_UNIX"):
        return 2
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect(argv[1])
        s.sendall(json.dumps(cmd).encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    except OSError:
        return 1
    finally:
        s.close()
    try:
        return 0 if json.loads(data.decode()).get("ok") else 1
    except ValueError:
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
