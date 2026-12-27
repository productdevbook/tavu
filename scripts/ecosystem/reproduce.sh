set -eu
project=${1:?Project name required}
read -r repo commit license < <(awk -v p="$project" -F '[ /]' '$2==p {print $0}' scripts/ecosystem/projects.txt)
test "${repo#*/}" = "$project"
test ! -e before
curl -fsSL "https://codeload.github.com/$repo/tar.gz/$commit" -o source.tgz
bash scripts/ecosystem/setup.sh "$project"
python3 -m scripts.ecosystem.run "$project" profile
case "$project" in
attrs|itsdangerous)
  (cd before && PYTHONPATH=$PWD/src python3 ../scripts/ecosystem/count.py "$project" >/dev/null)
  ;;
esac
test_suite() {
  result=0
  bash scripts/ecosystem/tests.sh "$project" "$1" >"$1.log" 2>&1 || result=$?
  tail -n 5 "$1.log"
  if [ "$project" = parso ] && [ "$result" = 1 ]; then
    grep '^FAILED ' "$1.log" >"$1.failures"
  else
    return "$result"
  fi
}
test_suite before
file=findings/$project/fix.patch
if [ ! -f "$file" ]; then exit 0; fi
cp -a before after
patch --fuzz=0 -d after -p1 <"$file"
test_suite after
if [ -f before.failures ] || [ -f after.failures ]; then diff before.failures after.failures; fi
python3 -m scripts.ecosystem.run "$project" compare
