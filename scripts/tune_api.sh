#!/usr/bin/env bash
set -euo pipefail
out=${1:?output directory required}
mkdir -p "$out"
go build -o "$out/load" scripts/api_load.go
for route in products batch; do
  script=products count=16000
  if [[ $route == batch ]]; then script=server count=400; fi
  printf '[["-route","%s","-n","%s"]]\n' "$route" "$count" > "$out/cases.json"
  printf '[["-route","%s","-n","37","-offset","3","-boundaries"]]\n' "$route" > "$out/check.json"
  extra=()
  if [[ -n ${TAVU_SUSTAIN_SECONDS:-} ]]; then
    printf '[["-route","%s"]]\n' "$route" > "$out/$route-timed.json"
    extra=(--sustain-seconds "$TAVU_SUSTAIN_SECONDS" --sustain-cases "$out/$route-timed.json")
    if [[ ${TAVU_SUSTAIN_LATENCY:-0} == 1 ]]; then extra+=(--sustain-latency); fi
  fi
  for runtime in node bun; do
    target="$out/$route-$runtime"
    "${TAVU:-dist/tavu-linux}" optimize --no-bolt --runs 5 --warmup-ms 200 --tree-ms 20 \
      --probe "$out/load" --cases "$out/cases.json" --verify-cases "$out/check.json" \
      "${extra[@]}" -o "$target" -- "$runtime" "example/$script.cjs"
    "${TAVU:-dist/tavu-linux}" verify "$target"
  done
done
