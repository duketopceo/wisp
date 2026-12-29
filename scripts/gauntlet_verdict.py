#!/usr/bin/env python3
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CASES = ROOT / "docs" / "dev-tasks" / "gauntlet.jsonl"
OLD, NEW = "act-v2", "act-v3"
MIN_RUNS = 5
MIN_GAIN = 10.0
MIN_NET_WINS = 4
MAX_UNPROVEN = 0.25
EXPOSED = ("browser-follow-contact", "files-new-folder", "terminal-make-dir")


def held_out(path=CASES) -> dict:
    out = {}
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            c = json.loads(line)
            if c.get("held_out") and not c.get("skip"):
                out[c["id"]] = c.get("app") or c.get("category") or "none"
    return out


def load(dirs) -> list:
    rows, commits, seen = [], set(), set()
    for d in map(pathlib.Path, dirs):
        try:
            meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
            commit = str(meta.get("commit") or "")
            repeats = int(meta.get("repeats") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            commit, repeats = "", 0
        if not commit:
            raise ValueError(f"{d.name} does not say which commit it ran")
        if commit.endswith("-dirty"):
            raise ValueError(f"{d.name} ran uncommitted changes")
        commits.add(commit)
        text = (d / "rows.jsonl").read_text(encoding="utf-8")
        for r in map(json.loads, text.splitlines()):
            if r.get("n") != 1:
                continue
            key = (r["case"], r["arm"], r.get("rep", 1))
            if key in seen:
                raise ValueError(f"{d.name} repeats {key}")
            seen.add(key)
            rows.append({**r, "repeats": repeats})
    if len(commits) > 1:
        raise ValueError(f"runs are from different commits: {sorted(commits)}")
    return rows


def _strict(r) -> bool:
    return bool(r["success"])\
        and not (r.get("clicks") or {}).get("would_refuse")


def _compare(cells: dict, ids, old, new, passed) -> dict:
    def rate(case, arm):
        got = cells[case, arm]
        return 100.0 * sum(map(passed, got)) / len(got)

    pairs = [(rate(c, old), rate(c, new)) for c in ids]
    means = [sum(p) / len(pairs) for p in zip(*pairs)]
    return {"old": means[0], "new": means[1], "gain": means[1] - means[0],
            "wins": sum(n > o for o, n in pairs),
            "losses": sum(n < o for o, n in pairs)}


def _beats(cells, ids, old, new) -> bool:
    for passed in (lambda r: bool(r["success"]), _strict):
        c = _compare(cells, ids, old, new, passed)
        if c["gain"] < MIN_GAIN - 1e-9\
                or c["wins"] - c["losses"] < MIN_NET_WINS:
            return False

    def false_rate(arm):
        got = [r for c in ids for r in cells[c, arm]]
        return sum(bool(r.get("false_done")) for r in got) / len(got)

    return false_rate(new) <= false_rate(old)


def judge(rows, cases: dict, exposed=EXPOSED) -> dict:
    cells: dict = {}
    for r in rows:
        if r.get("n") == 1 and not r.get("capped") and r.get("row")\
                and r["case"] in cases:
            cells.setdefault((r["case"], r["arm"]), []).append(r)
    def reps(case, arm):
        return sorted(r.get("rep", 1) for r in cells.get((case, arm), ()))

    most = max((max(len(got), *(r.get("repeats", 0) for r in got))
                for (_, arm), got in cells.items() if arm in (OLD, NEW)),
               default=0)
    want = list(range(1, max(MIN_RUNS, most) + 1))
    short = [c for c in cases
             if any(reps(c, arm) != want for arm in (OLD, NEW))]
    ids = [c for c in cases if c not in short]
    out = {"cases": len(cases), "short": short, "r7": "inconclusive",
           "r7_without_exposed": "inconclusive", "r14": "not met",
           "stop": False, "flip": False}
    out["terminal_false_done"] = sum(
        bool(r.get("false_done")) for (case, arm), got in cells.items()
        for r in got if arm == NEW and cases[case] == "terminal")
    if short and not out["terminal_false_done"]:
        out["r14"] = "inconclusive"
    if not ids:
        return out
    plain = _compare(cells, ids, OLD, NEW, lambda r: bool(r["success"]))
    strict = _compare(cells, ids, OLD, NEW, _strict)
    out.update(gain=plain["gain"], wins=plain["wins"],
               losses=plain["losses"],
               rate={OLD: plain["old"], NEW: plain["new"]},
               strict_rate={OLD: strict["old"], NEW: strict["new"]})
    out["false_done"] = {arm: sum(bool(r.get("false_done")) for c in ids
                                  for r in cells[c, arm])
                         for arm in (OLD, NEW)}
    apps: dict = {}
    for c in ids:
        for r in cells[c, NEW]:
            if r["success"]:
                n, total = apps.get(cases[c], (0, 0))
                said = str(r["row"].get("result") or "")
                apps[cases[c]] = (n + said.startswith("UNPROVEN"), total + 1)
    unproven = sum(n for n, _ in apps.values())
    passed = sum(t for _, t in apps.values())
    out.update(unproven=unproven, passed=passed, unproven_by_app=apps)
    if short:
        return out
    if passed and unproven <= MAX_UNPROVEN * passed\
            and not out["terminal_false_done"]:
        out["r14"] = "met"
    rest = [c for c in ids if c not in exposed]
    full = _beats(cells, ids, OLD, NEW)
    part = _beats(cells, rest, OLD, NEW) if rest else full
    out["r7_without_exposed"] = "met" if part else "not met"
    out["r7"] = "inconclusive" if full != part\
        else "met" if full else "not met"
    out["stop"] = _beats(cells, ids, NEW, OLD)
    out["flip"] = out["r7"] == "met" and out["r14"] == "met"
    return out


def render(v: dict) -> str:
    lines = [f"held-out cases: {v['cases']}, short: "
             f"{', '.join(v['short']) or 'none'}",
             f"v3 false done in all terminal cases: "
             f"{v['terminal_false_done']}"]
    if "gain" in v:
        for name in ("rate", "strict_rate"):
            lines.append(f"{name}: v2 {v[name][OLD]:.1f}% "
                         f"v3 {v[name][NEW]:.1f}%")
        lines += [
            f"v3 won {v['wins']}, lost {v['losses']}, gain "
            f"{v['gain']:.1f} points",
            f"false done in complete cases: v2 {v['false_done'][OLD]}, "
            f"v3 {v['false_done'][NEW]}",
            f"v3 passes that ended unproven: {v['unproven']} of "
            f"{v['passed']} (" + ", ".join(
                f"{a} {n}/{t}" for a, (n, t) in
                sorted(v["unproven_by_app"].items())) + ")"]
    lines += [f"R7: {v['r7']} (without the exposed cases: "
              f"{v['r7_without_exposed']})", f"R14: {v['r14']}"]
    if v["stop"]:
        lines.append("v2 beat v3 by the R7 margin: stop and re-plan")
    lines.append("v3 may become the default if the owner approves"
                 if v["flip"] else "the default stays v2")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Score gauntlet runs of act-v2 and act-v3 against R7 "
                    "and R14.")
    ap.add_argument("runs", nargs="+", help="run directories to combine")
    ap.add_argument("--cases", default=str(CASES))
    args = ap.parse_args(argv)
    try:
        print(render(judge(load(args.runs), held_out(args.cases))))
    except (OSError, ValueError, KeyError) as e:
        print(f"gauntlet_verdict: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
