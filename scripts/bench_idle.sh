#!/usr/bin/env bash
# Build the fixed-count probe and compare the same transformed script on both runtimes.
set -euo pipefail
out=${1:?Provide a new output directory}
mkdir "$out"
# Keep PSS attribution independent of other users of the installed executables.
bin=$(mktemp -d "$(realpath "$out")/.runtime.XXXXXXXX")
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$bin"' EXIT
for runtime in node bun; do
  cp -L --reflink=never "$(command -v "$runtime")" "$bin/$runtime"
done
export PATH="$bin:$PATH"
go build -trimpath -o "$out/load" scripts/api_load.go
cp example/products.cjs "$out/products.cjs"
node tavu_core/js_rewrite.mjs "$out/products.cjs" "$out/optimized.cjs"
bun tavu_core/js_rewrite.mjs "$out/products.cjs" "$out/bun.cjs"
cmp "$out/optimized.cjs" "$out/bun.cjs"
taskset -c "${NODE_CPUS:-0,1,6,7}" python3 scripts/bench_idle.py "$out" node "${@:2}" &
node_pid=$!
taskset -c "${BUN_CPUS:-2,3,8,9}" python3 scripts/bench_idle.py "$out" bun "${@:2}" &
bun_pid=$!
status=0
wait "$node_pid" || status=1
wait "$bun_pid" || status=1
if ((status)); then exit 1; fi
for runtime in node bun; do
  ./tavu idle-report "$out/idle-$runtime.json"
done
