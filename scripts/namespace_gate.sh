#!/usr/bin/env bash
# Run from the repository root. Creates a billable, short-lived Namespace instance.
set -euo pipefail
umask 077
out=${1:?Provide a new output directory}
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
if [[ ${2:-gate} == latency ]]; then
  cp scripts/bench_{latency,api}.py "$tmp/scripts/"
  cp example/products.cjs "$tmp/example/"
elif [[ ${2:-gate} == gate ]]; then
  cp dist/tavu-linux "$tmp/dist/"
  cp example/server.cjs "$tmp/example/"
else
  echo 'Expected gate or latency' >&2
  exit 1
fi
go build -trimpath -o "$tmp/out/load" scripts/api_load.go
cd "$tmp"
if [[ ${2:-gate} == latency ]]; then
  cat > gate.sh <<'LATENCY'
set -eu
export PATH=/bench/bin:$PATH
sha256sum -c hashes
python3 scripts/bench_latency.py out
tar -czf /tmp/reports.tgz out/latency.json
LATENCY
else
printf '%s\n' '[["-route","batch","-n","300"]]' >fixed.json
printf '%s\n' '[["-route","batch","-n","37","-offset","3","-boundaries"]]' >check.json
printf '%s\n' '[["-route","batch"]]' >timed.json
cat > gate.sh <<'GATE'
set -eu
export PATH=/bench/bin:$PATH
sha256sum -c hashes
dist/tavu-linux --version
node -v
bun --version
for r in node bun; do
  dist/tavu-linux optimize --probe out/load --cases fixed.json --verify-cases check.json --sustain-seconds 5 --sustain-latency --sustain-limit 2 --sustain-cases timed.json --runs 5 --warmup-ms 200 --tree-ms 20 -o "out/$r" -- "$r" example/server.cjs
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
