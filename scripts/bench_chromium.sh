#!/bin/bash
# Sequential profiles on a local fixture. No personal browsing data is used.
set -eu
chrome=${1:?Chrome or Chromium executable required}
out=${2:?New report directory required}
root=$(cd -P -- "$(dirname -- "$0")/.." && pwd)
mkdir -m 700 -- "$out"
temporary=$(mktemp -d)
trap 'rm -rf -- "$temporary"' EXIT
for shape in 24-3 24-24 48-4; do
    date -u
    "$root/tavu" optimize --tabs "${shape%-*}" --sites "${shape#*-}" \
        --runs 9 --settle 18 -o "$temporary/$shape" -- "$chrome"
    cp -- "$temporary/$shape/report.json" "$out/$shape.json"
done
date -u
