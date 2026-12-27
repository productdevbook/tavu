"""Compatibility entry point for the latency report verifier."""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tavu_core.latency import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        result = verify(json.loads(args.report.read_text()))
    except (
        AttributeError,
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
    ) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
