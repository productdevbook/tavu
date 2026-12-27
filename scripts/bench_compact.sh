#!/usr/bin/env bash
# Compare separate inodes to avoid sharing the installed runtime's executable pages.
set -euo pipefail
umask 077
out=${1:?Provide a new output directory}
mkdir "$out"
out=$(realpath "$out")
tavu=${TAVU:-./tavu}
tmp=$(mktemp -d "$out/.copies.XXXXXXXX")
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
mkdir "$tmp/base" "$tmp/compact"
for runtime in node bun; do
  cp -L --reflink=never "$(command -v "$runtime")" "$tmp/base/$runtime"
  "$tavu" compact "$tmp/base/$runtime" -o "$tmp/compact/$runtime" > "$out/$runtime-size.json"
  "$tavu" compare "$tmp/base/$runtime" "$tmp/compact/$runtime" \
    --runs 7 --cases example/runtime-cases.json --tree-ms 10 --report "$out/$runtime.json"
done
