import json
import os
import pathlib
import shlex
import socket
import stat
import struct
import sys
import threading

HOST_NAME = "com.wisp.browser"
PROTOCOL = 1
SOCKET_NAME = "browser.sock"
MAX_TO_BROWSER = 1024 * 1024                                           
MAX_FROM_BROWSER = 16 * 1024 * 1024                              
HELLO_TIMEOUT_S = 10.0
WRITER_TICK_S = 0.25
_LEN = struct.Struct("=I")

                                                                         
DEV_EXTENSION_ID = "cbbeeaamnkogifjkglfcklifijjnjpma"

                                                                           
BROWSERS = {
    "chrome": (".config/google-chrome/NativeMessagingHosts", True),
    "chromium": (".config/chromium/NativeMessagingHosts", True),
    "brave": (".config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
              False),
    "edge": (".config/microsoft-edge/NativeMessagingHosts", False),
}


class FrameError(ValueError):


    pass


def hello_error(msg: dict) -> tuple[str, str] | None:
    """Return the terminal handshake error for a browser frame, if any."""
    bad = ("bad_hello", f"expected hello with v={PROTOCOL}")
    if msg.get("t") != "hello":
        return bad
    version = msg.get("v")
    if not isinstance(version, int) or isinstance(version, bool):
        return bad
    if version != PROTOCOL:
        return ("protocol_mismatch",
                f"browser protocol v{version} is not supported; "
                f"host supports v{PROTOCOL}")
    return None


def encode_frame(obj: dict, limit: int = MAX_TO_BROWSER) -> bytes:
    body = json.dumps(obj, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    if len(body) > limit:
        raise FrameError(f"message is {len(body)} bytes; the most is {limit}")
    return _LEN.pack(len(body)) + body


def _read_exact(read, n: int) -> bytes:
    chunks, got = [], 0
    while got < n:
        b = read(n - got)
        if not b:
            raise EOFError("stream closed")
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


def read_frame(read, limit: int = MAX_FROM_BROWSER) -> dict:
    head = read(_LEN.size)
    if not head:
        raise EOFError("stream closed")
    if len(head) < _LEN.size:
        head += _read_exact(read, _LEN.size - len(head))
    (n,) = _LEN.unpack(head)
    if n > limit:
        raise FrameError(f"message is {n} bytes; the most is {limit}")
    try:
        raw = _read_exact(read, n)
    except EOFError as e:
        raise FrameError("message cut short") from e
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise FrameError("message is not valid JSON") from e
    if not isinstance(obj, dict):
        raise FrameError("message is not a JSON object")
    return obj


def _peer_uid(conn: socket.socket) -> int | None:
    if not hasattr(socket, "SO_PEERCRED"):
        return None
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                            struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


class NativeServer:

    def __init__(self, lane, path, *, uid_of=_peer_uid):
        self.lane = lane
        self.path = pathlib.Path(path)
        self._uid_of = uid_of
        self._sock = None
        self._conns: set = set()
        self._lock = threading.Lock()
        self._closed = threading.Event()

    def start(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.parent.stat().st_uid == os.getuid():
            os.chmod(self.path.parent, 0o700)
        self._clear_stale()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            s.bind(str(self.path))
        finally:
            os.umask(old)
        os.chmod(self.path, 0o600)
        s.listen(4)
        self._sock = s
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _clear_stale(self) -> None:
        try:
            mode = self.path.lstat().st_mode
        except FileNotFoundError:
            return
        if not stat.S_ISSOCK(mode):
            raise OSError(f"{self.path} exists and is not a socket")
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(1.0)
        try:
            probe.connect(str(self.path))
        except OSError:
            self.path.unlink()                                      
            return
        finally:
            probe.close()
        raise OSError(f"another wispd already serves {self.path}")

    def close(self) -> None:
        self._closed.set()
        s, self._sock = self._sock, None
        if s is not None:
            try:
                s.close()
            except OSError:
                pass
        with self._lock:
            conns = list(self._conns)
        for c in conns:
            _shutdown(c)
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    def _accept_loop(self) -> None:
        while not self._closed.is_set():
            try:
                conn, _ = self._sock.accept()
            except (OSError, AttributeError):
                return
            threading.Thread(target=self._serve, args=(conn,),
                             daemon=True).start()

    def _send(self, conn, wlock, obj: dict) -> None:
        data = encode_frame(obj)
        with wlock:
            conn.sendall(data)

    def _serve(self, conn: socket.socket) -> None:
        wlock = threading.Lock()
        token = object()
        attached = False
        try:
            uid = self._uid_of(conn)
            if uid is not None and uid != os.getuid():
                return
            conn.settimeout(HELLO_TIMEOUT_S)
            hello = read_frame(conn.recv)
            refusal = hello_error(hello)
            if refusal:
                code, message = refusal
                self._send(conn, wlock, {
                    "t": "error", "code": code, "message": message})
                return
            conn.settimeout(None)
            with self._lock:
                older = list(self._conns)
                self._conns.add(conn)
            for c in older:                                                  
                _shutdown(c)
            self.lane.native_attach(token)
            attached = True
            self._send(conn, wlock, {"t": "hello_ok", "v": PROTOCOL})
            threading.Thread(target=self._write_loop,
                             args=(conn, wlock), daemon=True).start()
            self._read_loop(conn, wlock)
        except (OSError, EOFError, FrameError):
            pass
        finally:
            if attached:
                self.lane.native_detach(token)
            with self._lock:
                self._conns.discard(conn)
            _shutdown(conn)

    def _read_loop(self, conn, wlock) -> None:
        while True:
            msg = read_frame(conn.recv)
            kind = msg.get("t")
            if kind == "result":
                self.lane.deliver(msg)
            elif kind == "stop":
                self.lane.stop()
            elif kind == "ping":
                self._send(conn, wlock, {"t": "pong"})
            elif kind == "bye":
                return
            else:
                self._send(conn, wlock, {
                    "t": "error", "code": "unknown_message",
                    "message": f"unknown message type {str(kind)[:40]!r}"})

    def _write_loop(self, conn, wlock) -> None:
        while not self._closed.is_set():
            with self._lock:
                if conn not in self._conns:
                    return
            cmd = self.lane.next_command(WRITER_TICK_S)
            if not cmd:
                continue
            try:
                self._send(conn, wlock, {"t": "cmd", "cmd": cmd})
            except FrameError:
                self.lane.deliver({"id": cmd.get("id"), "ok": False,
                                   "error": "the command is too large to send"})
            except OSError:
                self.lane.requeue(cmd)
                return


def _shutdown(conn) -> None:
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        conn.close()
    except OSError:
        pass


def relay(stdin, stdout, sock_path, *, connect_timeout: float = 5.0) -> int:
    def say(obj):
        stdout.write(encode_frame(obj))
        stdout.flush()

    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(connect_timeout)
    try:
        s.connect(str(sock_path))
    except OSError:
        s.close()
        say({"t": "error", "code": "wisp_unavailable",
             "message": "Wisp is not running, or its browser lane is off."})
        return 0
    s.settimeout(None)
    try:
        first = read_frame(stdin.read)
    except EOFError:
        _shutdown(s)
        return 0
    except FrameError:
        say({"t": "error", "code": "bad_hello",
             "message": f"expected hello with v={PROTOCOL}"})
        _shutdown(s)
        return 0
    refusal = hello_error(first)
    if refusal:
        say({"t": "error", "code": refusal[0], "message": refusal[1]})
        _shutdown(s)
        return 0
    try:
        s.sendall(encode_frame(first, MAX_FROM_BROWSER))
    except (FrameError, OSError):
        say({"t": "error", "code": "wisp_unavailable",
             "message": "Wisp is not running, or its browser lane is off."})
        _shutdown(s)
        return 0

    def up() -> None:                              
        try:
            while True:
                msg = read_frame(stdin.read)
                s.sendall(encode_frame(msg, MAX_FROM_BROWSER))
        except (EOFError, FrameError, OSError):
            pass
        finally:
            _shutdown(s)

    t = threading.Thread(target=up, daemon=True)
    t.start()
    try:
        while True:
            say(read_frame(s.recv, MAX_TO_BROWSER))
    except (EOFError, FrameError, OSError):
        pass
    finally:
        _shutdown(s)
    return 0


def main(argv: list[str]) -> int:
    from .. import config
    return relay(sys.stdin.buffer, sys.stdout.buffer,
                 config.RUN_DIR / SOCKET_NAME)


def launcher_path(data_dir: pathlib.Path) -> pathlib.Path:
    return data_dir / "native-host" / "wisp-nmhost"


def _write_private(path: pathlib.Path, text: str, mode: int) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    tmp.replace(path)


def host_manifest(launcher: pathlib.Path, ext_ids: list[str]) -> dict:
    return {"name": HOST_NAME,
            "description": "Wisp browser lane",
            "path": str(launcher),
            "type": "stdio",
            "allowed_origins": [f"chrome-extension://{i}/" for i in ext_ids]}


def _valid_id(i: str) -> bool:
    return len(i) == 32 and all("a" <= c <= "p" for c in i)


def plan_install(home: pathlib.Path, data_dir: pathlib.Path,
                 ext_ids: list[str], browsers: list[str] | None = None):
    bad = [i for i in ext_ids if not _valid_id(i)]
    if bad:
        return None, [], f"not an extension id: {bad[0]!r}"
    if not ext_ids:
        return None, [], "no extension id (pass --extension-id or --dev)"
    names = browsers or [
        b for b, (rel, _) in BROWSERS.items()
        if (home / pathlib.Path(rel).parent).is_dir()]
    unknown = [b for b in names if b not in BROWSERS]
    if unknown:
        return None, [], f"unknown browser {unknown[0]!r}"
    if not names:
        return None, [], "no supported browser found under " + str(home)
    targets = [(b, home / BROWSERS[b][0] / f"{HOST_NAME}.json")
               for b in names]
    return launcher_path(data_dir), targets, ""


def install_host(home: pathlib.Path, data_dir: pathlib.Path,
                 python: str, wispd: str, ext_ids: list[str],
                 browsers: list[str] | None = None,
                 rust: str | None = None) -> dict:
    """Write the host launcher and browser manifests.

    When the Rust core is present, the installed launcher points at it so the
    browser does not depend on Python staying ready. Otherwise it falls back
    to the Python entrypoint.
    """
    launcher, targets, err = plan_install(home, data_dir, ext_ids, browsers)
    if err:
        raise ValueError(err)
    command = [rust, "nmhost"] if rust else [python, wispd, "nmhost"]
    _write_private(launcher,
                   "#!/bin/sh\nexec " + shlex.join(command) + ' "$@"\n',
                   0o700)

    written = []
    for browser, path in targets:
        _write_private(path, json.dumps(host_manifest(launcher, ext_ids),
                                        indent=2) + "\n", 0o600)
        written.append({"browser": browser, "path": str(path),
                        "documented": BROWSERS[browser][1]})
    record = {"launcher": str(launcher),
              "manifests": [w["path"] for w in written]}
    _write_private(data_dir / "browser" / "host-install.json",
                   json.dumps(record, indent=2) + "\n", 0o600)
    return {"launcher": str(launcher), "manifests": written}


def uninstall_host(data_dir: pathlib.Path) -> list[str]:
    rec_path = data_dir / "browser" / "host-install.json"
    try:
        rec = json.loads(rec_path.read_text())
    except (OSError, ValueError):
        return []
    removed = []
    for p in rec.get("manifests", []):
        path = pathlib.Path(p)
        try:
            if json.loads(path.read_text()).get("name") != HOST_NAME:
                continue
            path.unlink()
            removed.append(str(path))
        except (OSError, ValueError):
            continue
    launcher = pathlib.Path(rec.get("launcher", ""))
    if launcher == launcher_path(data_dir) and launcher.is_file():
        launcher.unlink()
        removed.append(str(launcher))
    rec_path.unlink(missing_ok=True)
    return removed


def status(home: pathlib.Path, data_dir: pathlib.Path,
           sock_path: pathlib.Path) -> dict:
    rows = []
    for browser, (rel, documented) in BROWSERS.items():
        path = home / rel / f"{HOST_NAME}.json"
        row = {"browser": browser, "path": str(path),
               "documented": documented, "installed": path.is_file(),
               "origins": []}
        if row["installed"]:
            try:
                row["origins"] = json.loads(
                    path.read_text()).get("allowed_origins", [])
            except (OSError, ValueError):
                row["installed"] = False
        rows.append(row)
    launcher = launcher_path(data_dir)
    live = False
    mode = ""
    if sock_path.exists():
        mode = oct(stat.S_IMODE(sock_path.stat().st_mode))
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(1.0)
        try:
            probe.connect(str(sock_path))
            live = True
        except OSError:
            live = False
        finally:
            probe.close()
    return {"browsers": rows, "launcher": str(launcher),
            "launcher_ok": launcher.is_file() and os.access(launcher, os.X_OK),
            "socket": str(sock_path), "socket_mode": mode,
            "socket_live": live}
