import json
import math
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = "project commit file function cause limits reproduce status".split()
METRICS = ("seconds", "peak_kib")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def samples(rows, count):
    require(isinstance(rows, list) and len(rows) == count, "Incorrect measurement count")
    for row in rows:
        for key in (*METRICS, "cpu_seconds"):
            v = row[key]
            require(type(v) in (float, int) and math.isfinite(v) and v > 0, "Invalid measurement")
        for stream in ("stdout", "stderr"):
            require(digest(row[stream]), "Invalid stream digest")


def passes(before, after):
    ratios = []
    wins = []
    for key in METRICS:
        a, b = ([row[key] for row in rows] for rows in (before, after))
        ratios.append(statistics.median(b) / statistics.median(a))
        wins.append(sum(x > y for x, y in zip(a, b)))
    return max(ratios) <= 1.05 and any(r <= 0.97 and w >= 5 for r, w in zip(ratios, wins))


def project_sample(row, count, metric):
    value = row.get(metric)
    return (
        type(row.get(count)) is int
        and row[count] > 0
        and type(value) in (float, int)
        and math.isfinite(value)
        and value >= 0
    )


def validate(data, repo, commit, patch):
    for field in FIELDS:
        require(isinstance(data[field], str) and data[field].strip(), f"Missing field · {field}")
    require(
        (data["project"], data["commit"]) == (repo, commit)
        and re.fullmatch("[a-f0-9]{40}", commit),
        "Version mismatch",
    )
    require(
        data["reproduce"] == "bash scripts/ecosystem/reproduce.sh " + repo.split("/")[1],
        "Command mismatch",
    )
    status = data["status"]
    require(status in ("confirmed", "rejected", "unfixed", "none"), "Invalid status")
    require((patch is not None) == (status == "confirmed"), "Patch conflicts with decision")
    if patch is not None:
        file = data["file"]
        require(
            patch.startswith(f"--- a/{file}\n+++ b/{file}\n@@ ")
            and any(line.startswith("+") for line in patch.splitlines()[3:]),
            "Wrong patch target",
        )
    ev = data["evidence"]
    for field in ("repetition", "upstream"):
        require(isinstance(ev[field], str) and ev[field].strip(), "Missing evidence")
    samples(ev["scale"], 4)
    hot = ev["hotspots"]
    require(isinstance(hot, list) and 1 <= len(hot) <= 3, "Missing profile")
    for row in hot:
        require(
            all(isinstance(row[k], str) and row[k].strip() for k in ("file", "function"))
            and type(row["line"]) is int
            and row["line"] > 0
            and (
                project_sample(row, "calls", "self_ms")
                or project_sample(row, "samples", "sample_percent")
            ),
            "Invalid profile row",
        )
    require(data["function"] in [r["function"] for r in hot], "Function missing from profile")
    tests = data["tests"]
    require(isinstance(tests["before"], str) and tests["before"].strip(), "Missing test result")
    before, after = data["before"], data["after"]
    if status in ("unfixed", "none"):
        require(
            before == after == ev["checks"] == [] and tests["after"] is None,
            "Unexpected comparison",
        )
        return
    samples(before, 7)
    samples(after, 7)
    require(isinstance(tests["after"], str) and tests["after"].strip(), "Missing patch test")
    require(
        isinstance(ev["checks"], list)
        and len(ev["checks"]) == 2
        and all(map(digest, ev["checks"])),
        "Missing independent input",
    )
    same = all(row[k] == ev["scale"][2][k] for row in before + after for k in ("stdout", "stderr"))
    accepted = same and tests["before"] == tests["after"] and passes(before, after)
    require(accepted == (status == "confirmed"), "Decision disagrees with measurements")


def main():
    pins = [
        line.split() for line in (ROOT / "scripts/ecosystem/projects.txt").read_text().splitlines()
    ]
    names = {repo.split("/")[1] for repo, _, _ in pins}
    folder = ROOT / "findings"
    require(
        len(names) == 10 and names == {d.name for d in folder.iterdir() if d.is_dir()},
        "Project list mismatch",
    )
    for repo, commit, _ in pins:
        path = folder / repo.split("/")[1]
        try:
            require((path / "README.md").read_text().strip(), "Empty handoff note")
            patch = path / "fix.patch"
            validate(
                json.loads((path / "finding.json").read_text()),
                repo,
                commit,
                patch.read_text() if patch.exists() else None,
            )
        except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError) as error:
            raise SystemExit(f"{repo} · {error}") from error
    print("Verified 10 finding packages.")


if __name__ == "__main__":
    main()
