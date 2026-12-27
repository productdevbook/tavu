set -eu
mkdir before dist
gcc -O2 native/runner.c -o dist/tavu-runner
tar xzf source.tgz -C before --strip-components=1
cd before
case "$1" in
fast-*)
  node -v
  npm install --ignore-scripts --no-audit --no-fund --legacy-peer-deps
  if [ "$1" = fast-deep-equal ]; then npm run build; fi
  ;;
*)
  python3 -V
  pip install -q pytest==8.3.5 hypothesis==6.130.0 mock==5.2.0 sortedcontainers==2.4.0 markupsafe==3.0.2
  case "$1" in
  itsdangerous) pip install -q freezegun==1.5.5 ;;
  jinja) pip install -q trio==0.35.0 ;;
  tinydb) pip install -q pytest-cov==7.1.0 ;;
  esac
  if [ "$1" = attrs ]; then pip install -q attrs==25.3.0; fi
  if [ "$1" = markupsafe ]; then pip install -q setuptools==75.8.0; python3 setup.py build_ext --inplace; fi
  ;;
esac
