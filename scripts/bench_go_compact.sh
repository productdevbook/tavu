#!/usr/bin/env bash
# Build the same HTTP load generator from two empty Go caches, without installing anything.
set -euo pipefail
umask 077
out=${1:?Provide a new output directory}
mkdir "$out"
out=$(realpath "$out")
root=$(go env GOROOT)
tools=$(go env GOTOOLDIR)
export GOROOT="$root" GOPROXY=off GOTOOLCHAIN=local CGO_ENABLED=0
tavu=${TAVU:-./tavu}
mkdir "$out"/{tools,stats}
for file in "$root/bin/go" "$root/bin/gofmt" "$tools"/{asm,cgo,compile,cover,fix,link,preprofile,vet}; do
  [[ -f $file ]] || continue
  name=$(basename "$file")
  "$tavu" compact "$file" -o "$out/tools/$name" > "$out/stats/$name.json"
done
cat > "$out/use-small" <<'WRAPPER'
#!/usr/bin/env bash
set -eu
tool=${1##*/}
shift
case "$tool" in
  asm|compile|link|preprofile) ;;
  *) exit 2 ;;
esac
echo "$tool" >> "$TAVU_GO_OUT/tools-used"
exec "$TAVU_GO_OUT/tools/$tool" "$@"
WRAPPER
chmod 700 "$out/use-small"
export TAVU_GO_OUT="$out"
for mode in original compact; do
  export GOCACHE="$out/cache-$mode"
  go="$root/bin/go"
  flags=()
  if [[ $mode == compact ]]; then
    go="$out/tools/go"
    flags=(-toolexec "$out/use-small")
  fi
  "$go" build -trimpath -buildvcs=false "${flags[@]}" -o "$out/$mode" scripts/api_load.go
done
cmp "$out/original" "$out/compact"
for name in asm compile link; do grep -qx "$name" "$out/tools-used"; done
"$root/bin/gofmt" "$root/src/go/types" > "$out/expected"
"$out/tools/gofmt" "$root/src/go/types" > "$out/actual"
cmp "$out/expected" "$out/actual"
"$tavu" compact "$out/compact" -o "$out/load-small" > "$out/stats/api-load.json"
sha256sum "$out"/{original,compact}
sort "$out/tools-used" | uniq -c
