#!/usr/bin/env bash
# Build the import map once, then measure just the native Go compiler.
set -euo pipefail
out=${1:?Provide a new output directory}
mkdir "$out"
root=$(go env GOROOT)
export GOPROXY=off
"$root/bin/go" list -export -deps -f '{{if .Export}}packagefile {{.ImportPath}}={{.Export}}{{end}}' encoding/json go/types unicode > "$out/importcfg"
python3 - "$root" "$out" <<'PY'
import json
import subprocess
import sys
from pathlib import Path
root, out = map(Path, sys.argv[1:])
def args(pkg):
    meta = json.loads(subprocess.check_output([root / "bin/go", "list", "-json", pkg]))
    if meta.get("CgoFiles") or not meta.get("GoFiles"):
        raise ValueError(pkg)
    return ["-p", pkg, *[str(Path(meta["Dir"]) / f) for f in meta["GoFiles"]]]
(out / "cases.json").write_text(json.dumps([args("encoding/json"), args("go/types")]))
(out / "verify.json").write_text(json.dumps([args("unicode")]))
PY
tavu=${TAVU:-./tavu}
"$tavu" optimize --no-bolt --tree-ms 10 --runs 5 --cases "$out/cases.json" \
  --verify-cases "$out/verify.json" --output-file result.o -o "$out/result" -- \
  "$root/pkg/tool/$(go env GOHOSTOS)_$(go env GOHOSTARCH)/compile" -importcfg "$out/importcfg" -o '{output}'
"$tavu" verify "$out/result"
