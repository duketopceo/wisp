"""Recording fake ``ydotool``: every call is logged and exits 0, so the
``key`` tool (ydotool key ...) returns its normal ``KEY`` result in a
replayed turn without a uinput device."""


class FakeYdotool:
    NAME = "ydotool"

    def __init__(self, bins, script: dict | None = None):
        self.bins = bins
        bins.install(self.NAME, dict(script or {}))

    def commands(self) -> list:
        """Recorded invocations as argv lists (without the program)."""
        return [c["argv"] for c in self.bins.calls(self.NAME)]
