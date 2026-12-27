#!/usr/bin/env bash
# Run from the repository root. Creates a billable, short-lived Namespace instance.
set -euo pipefail
umask 077
out=${1:?Provide a new output directory}
mode=${2:-gate}
matrix=
if [[ $mode == matrix-node || $mode == matrix-bun ]]; then
  matrix=${mode#matrix-}
  mode=source
fi
mkdir "$out"
out=$(realpath "$out")
tmp=$(mktemp -d)
cleanup() {
  if [[ -s "$out/id" ]]; then
    nsc destroy --force "$(cat "$out/id")" || echo "Check instance expiry in Namespace" >&2
  fi
  python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$tmp"
}
trap cleanup EXIT
mkdir -p "$tmp"/{bin,dist,example,out,scripts}
cp -L "$(command -v node)" "$(command -v bun)" "$tmp/bin/"
if [[ $mode == latency || $mode == source || $mode == low || $mode == stride ]]; then
  if [[ $mode == low || $mode == stride ]]; then touch "$tmp/example/low-memory"; fi
  if [[ -n $matrix ]]; then printf '%s\n' "$matrix" > "$tmp/example/matrix"; fi
  cp scripts/bench_{latency,api}.py "$tmp/scripts/"
  cp example/products.cjs "$tmp/example/"
  if [[ $mode == source || $mode == low || $mode == stride ]]; then
    for runtime in node bun; do
      "$runtime" tavu_core/js_rewrite.mjs example/products.cjs "$tmp/example/$runtime.cjs"
    done
    cmp "$tmp/example/node.cjs" "$tmp/example/bun.cjs"
    mv "$tmp/example/bun.cjs" "$tmp/verified-bun.cjs"
    mv "$tmp/example/node.cjs" "$tmp/example/optimized.cjs"
    if [[ $mode == stride ]]; then
      for runtime in node bun; do
        "$runtime" tavu_core/js_rewrite.mjs example/products.cjs "$tmp/$runtime.cjs" --keep-table
      done
      cmp "$tmp/node.cjs" "$tmp/bun.cjs"
      mv "$tmp/node.cjs" "$tmp/example/full.cjs"
      if cmp -s "$tmp/example/full.cjs" "$tmp/example/optimized.cjs"; then
        echo 'No stride candidate' >&2
        exit 1
      fi
    fi
  fi
elif [[ $mode == gate || $mode == products ]]; then
  cp dist/tavu-linux "$tmp/dist/"
  if [[ $mode == products ]]; then
    cp example/products.cjs "$tmp/example/"
  else
    cp example/server.cjs "$tmp/example/"
  fi
else
  echo 'Expected gate, products, latency, source, low, stride, matrix-node or matrix-bun' >&2
  exit 1
fi
go build -trimpath -o "$tmp/out/load" scripts/api_load.go
cd "$tmp"
if [[ $mode == latency || $mode == source || $mode == low || $mode == stride ]]; then
  cat > gate.sh <<'LATENCY'
set -eu
export PATH=/bench/bin:$PATH
sha256sum -c hashes
opts=()
if [[ -f example/optimized.cjs ]]; then opts=(--source example/optimized.cjs); fi
if [[ -f example/low-memory ]]; then opts+=(--low-memory); fi
if [[ -f example/full.cjs ]]; then opts+=(--stride); fi
if [[ -f example/matrix ]]; then opts+=(--factorial "$(cat example/matrix)"); fi
python3 scripts/bench_latency.py out "${opts[@]}"
tar -czf /tmp/reports.tgz out/latency.json
LATENCY
else
  route=batch
  count=300
  if [[ $mode == products ]]; then
    route=products
    count=16000
    printf '%s\n' '[["-route","products","-concurrency","1"],["-route","products","-concurrency","16"],["-route","products","-concurrency","64"]]' >timed.json
  else
    printf '%s\n' '[["-route","batch"]]' >timed.json
  fi
  printf '[["-route","%s","-n","%s"]]\n' "$route" "$count" >fixed.json
  printf '[["-route","%s","-n","37","-offset","3","-boundaries"]]\n' "$route" >check.json
  cat > gate.sh <<'GATE'
set -eu
export PATH=/bench/bin:$PATH
sha256sum -c hashes
dist/tavu-linux --version
node -v
bun --version
script=example/server.cjs
seconds=5
limit=2
if [[ -f example/products.cjs ]]; then
  script=example/products.cjs
  seconds=3
  limit=1
fi
for r in node bun; do
  dist/tavu-linux optimize --probe out/load --cases fixed.json --verify-cases check.json --sustain-seconds "$seconds" --sustain-latency --sustain-limit "$limit" --sustain-cases timed.json --runs 5 --warmup-ms 200 --tree-ms 20 -o "out/$r" -- "$r" "$script"
  dist/tavu-linux verify "out/$r"
done
tar -czf /tmp/reports.tgz out/node/report.json out/bun/report.json
GATE
fi
shopt -s nullglob
sha256sum bin/* dist/* scripts/* example/* out/load *.json gate.sh > hashes
cp hashes "$out/"
tar -I 'gzip -1' -cf payload.tgz bin dist scripts example out *.json hashes gate.sh
if [[ ${TAVU_PREPARE_ONLY:-0} == 1 ]]; then
  tar -tzf payload.tgz
  exit 0
fi
# Parse all remote steps before starting a long benchmark so local edits cannot interrupt download.
run_remote() {
  nsc auth check-login
  nsc create --bare --machine_type 8x16 --duration 9m --purpose 'Tavu sustained selection validation' --cidfile "$out/id" --wait_timeout 2m
  id=$(cat "$out/id")
  nsc instance upload "$id" payload.tgz /tmp/test.tgz
  nsc ssh -T "$id" 'set -e
docker run --name tavu-test -d --init python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3 sleep 540 >/tmp/containerid
docker cp /tmp/test.tgz tavu-test:/tmp/test.tgz
docker exec tavu-test mkdir /bench
docker exec -w /bench tavu-test bash -ec "tar -xzf /tmp/test.tgz; bash gate.sh"
docker cp tavu-test:/tmp/reports.tgz /tmp/reports.tgz'
  nsc instance download "$id" /tmp/reports.tgz "$out/reports.tgz"
}
# Parse the exit together with the call so edits during upload cannot append shell input.
{
  run_remote
  exit 0
}
