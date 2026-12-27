import json
import os
import pstats
import sys
import tempfile
from pathlib import Path

from tavu_core.measure import measure
from tavu_core.profile import js_profile

project, mode = sys.argv[1:]
base = Path.cwd()
js = project.startswith("fast-")
program = "node" if js else "python3"
script = Path(__file__).with_name("load.cjs" if js else "load.py").resolve()


def sample(version, size, offset=0, options=()):
    folder = base / version
    os.chdir(folder)
    env = dict(os.environ, PYTHONPATH=f"{folder}/src:{folder}")
    args = [*options, str(script), project, str(size), str(offset)]
    row = measure(program, args, 120, env=env, diagnostics=True)
    return row


def profile():
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "stats"
        flags = (
            ["--cpu-prof", f"--cpu-prof-dir={work}"] if js else ["-m", "cProfile", "-o", str(path)]
        )
        if project == "fast-json-stringify":
            flags.extend(["--no-turbo-inlining", "--cpu-prof-interval=100"])
        check = sample("before", 4, options=flags)
        if js:
            hot = js_profile(Path(work))
        else:
            stats = pstats.Stats(str(path)).stats
            hot = [
                dict(
                    file=file.removeprefix(str(base / "before") + "/"),
                    line=line,
                    function=name,
                    calls=v[1],
                    self_ms=round(v[2] * 1000, 3),
                )
                for (file, line, name), v in sorted(stats.items(), key=lambda item: -item[1][2])
                if file.startswith(str(base / "before") + "/")
            ][:3]
        scale = [sample("before", n) for n in (1, 2, 4, 8)]
        if check["stdout"] != scale[2]["stdout"]:
            raise ValueError("Profile output changed")
        return dict(hotspots=hot, scale=scale)


def compare():
    results = {"before": [], "after": []}
    checks = []
    for size, offset in [(1, 37), (2, 101)]:
        a, b = [sample(v, size, offset) for v in results]
        if (a["stdout"], a["stderr"]) != (b["stdout"], b["stderr"]):
            raise ValueError("Verification output changed")
        checks.append(a["stdout"])
    for i in range(7):
        for v in reversed(results) if i % 2 else results:
            row = sample(v, 4)
            results[v].append(row)
            if i or v == "after":
                for stream in ("stdout", "stderr"):
                    if row[stream] != results["before"][0][stream]:
                        raise ValueError("Measurement output changed")
    return dict(**results, checks=checks)


print(json.dumps(profile() if mode == "profile" else compare()))
