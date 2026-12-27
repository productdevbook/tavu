set -eu
cd "$2"
case "$1" in
fast-*) npm test ;;
*) PYTHONPATH=$PWD/src:$PWD python3 -m pytest -q ;;
esac
