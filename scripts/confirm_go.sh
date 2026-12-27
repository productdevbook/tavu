#!/usr/bin/env bash
# Independent comparison for the Go 2/150 experiment.
set -euo pipefail
out=${1:?Pass the directory created by scripts/bench_go.sh}
root=$(go env GOROOT)
tavu=${TAVU:-./tavu}
if [[ -v GOMAXPROCS || -v GOGC || -v GOMEMLIMIT ]]; then
  echo 'Run in a shell without Go concurrency or GC overrides' >&2
  exit 1
fi
mkdir "$out/pair"
for name in original limited; do
  file="$out/pair/$name"
  {
    echo '#!/usr/bin/env bash'
    if [[ $name == limited ]]; then echo 'export GOMAXPROCS=2 GOGC=150'; fi
    printf 'exec %q "$@"\n' "$root/bin/gofmt"
  } > "$file"
  chmod 700 "$file"
done
"$tavu" compare "$out/pair/original" "$out/pair/limited" --tree-ms 10 --runs 9 \
  --cases "$out/cases.json" --report "$out/pair/report.json"
