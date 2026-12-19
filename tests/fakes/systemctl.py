

class FakeSystemctl:
    NAME = "systemctl"

    def __init__(self, bins, script: dict | None = None):
        self.bins = bins
        bins.install(self.NAME, dict(script or {}))

    def _calls(self) -> list:
        return self.bins.calls(self.NAME)

    def commands(self) -> list:
        return [" ".join([c["verb"], *c["units"]]).strip()
                for c in self._calls() if "verb" in c]

    def violations(self) -> list:
        return [c["argv"] for c in self._calls() if "violation" in c]

    def state(self, unit: str) -> str:
        import json
        unit = unit if "." in unit else unit + ".service"
        try:
            st = json.loads(self.bins.state_file(self.NAME).read_text())
        except (OSError, ValueError):
            st = None
        if st is None:
            conf = self.bins.config(self.NAME).get("units", {})
            ent = conf.get(unit, "inactive")
        else:
            ent = st.get(unit, "inactive")
        return ent.get("state", "inactive") if isinstance(ent, dict)\
            else ent
