#!/usr/bin/env bash
# Format Go source trees to stdout. Never pass -w to gofmt.
set -euo pipefail
out=${1:?Provide a new output directory}
mkdir "$out"
root=$(go env GOROOT)
python3 - "$root/src" "$out" <<'PY'
import json
import sys
from pathlib import Path
src, out = map(Path, sys.argv[1:])
for name, dirs in [("cases", ["net/http", "encoding/json"]), ("verify", ["go/types"])]:
    (out / (name + ".json")).write_text(json.dumps([[str(src / d)] for d in dirs]))
PY
tavu=${TAVU:-./tavu}
"$tavu" optimize --no-bolt --tree-ms 10 --runs 7 --cases "$out/cases.json" \
  --verify-cases "$out/verify.json" -o "$out/result" -- "$root/bin/gofmt"
"$tavu" verify "$out/result"
