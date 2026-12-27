import runpy
import sys
from collections import Counter
from pathlib import Path

project = sys.argv[1]
counts = Counter()


def record(frame, event, result):
    if event != "call":
        return
    name = frame.f_code.co_name
    if name == "want_bytes" and project == "itsdangerous":
        v = frame.f_locals
        counts[type(v["s"]), v["s"], v["encoding"], v["errors"]] += 1
    elif name == "has" and project == "attrs" and frame.f_code.co_filename.endswith("_funcs.py"):
        counts[frame.f_locals["cls"]] += 1


sys.argv = ["load.py", project, "4", "0"]
sys.setprofile(record)
runpy.run_path(str(Path(__file__).with_name("load.py")))
sys.setprofile(None)
print(len(counts), sum(counts.values()), [n for _, n in counts.most_common(5)], file=sys.stderr)
