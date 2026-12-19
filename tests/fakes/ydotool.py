

class FakeYdotool:
    NAME = "ydotool"

    def __init__(self, bins, script: dict | None = None):
        self.bins = bins
        bins.install(self.NAME, dict(script or {}))

    def commands(self) -> list:
        return [c["argv"] for c in self.bins.calls(self.NAME)]
