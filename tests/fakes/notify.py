

class FakeNotify:
    NAME = "notify-send"

    def __init__(self, bins, script: dict | None = None):
        self.bins = bins
        bins.install(self.NAME, {})
        bins.install("gdbus", {})
        bins.configure(self.CFG, dict(script or {}))

    CFG = "notify"                                               

    def script(self, **kw) -> None:
        self.bins.update(self.CFG, **kw)

    @property
    def notifications(self) -> list:
        return [c["notification"] for c in self.bins.calls()
                if c["bin"] in ("notify-send", "gdbus")
                and "notification" in c]

    def _state(self) -> dict:
        import json
        try:
            return json.loads(self.bins.state_file(self.CFG).read_text())
        except (OSError, ValueError):
            return {}

    def closed(self) -> list:
        return [tuple(s["args"]) for s in self._state().get("signals", [])
                if s["kind"] == "NotificationClosed"]

    def _push(self, kind: str, args: list) -> None:
        import fcntl

        def _lock(lk):
            fcntl.flock(lk, fcntl.LOCK_EX)
        import json
        p = self.bins.state_file(self.CFG)
        with open(str(p) + ".lock", "w") as lk:
            _lock(lk)
            st = self._state() or {"next": 1, "live": {}, "signals": []}
            st["signals"].append({"kind": kind, "args": args, "at": 0})
            p.write_text(json.dumps(st))

    def invoke(self, nid: int, action: str) -> None:
        self._push("ActionInvoked", [nid, action])

    def close(self, nid: int, reason: int = 3) -> None:
        self._push("NotificationClosed", [nid, reason])

    @property
    def last(self) -> dict | None:
        n = self.notifications
        return n[-1] if n else None

    def bodies(self) -> list:
        return [n["body"] for n in self.notifications]

    def live_bodies(self) -> list:
        st = self._state()
        return [v["body"] for _, v in sorted(
            st.get("live", {}).items(), key=lambda kv: int(kv[0]))]
