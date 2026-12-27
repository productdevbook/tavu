# Tavu on Apple Silicon

The experimental macOS port runs foreground commands and benchmarks Chrome or Chromium in a fresh profile. Tests used ARM64 Python 3.13 and Apple Clang. Intel Macs, Safari and iOS are untested.

## Run from a checkout

Use Python 3.11 or newer. Install the runtime for your program separately.

```sh
python3 tavu.py doctor
python3 tavu.py optimize --tabs 24 --sites 3 --runs 8 --settle 2 --timeout 60 \
  -o trial -- "/Applications/Google Chrome.app"
python3 tavu.py verify trial
open trial/report.html
./trial/run
```

Choose a new output directory for each test. The launcher creates a persistent profile inside the result directory. It leaves the normal Chrome profile alone. The tests use temporary profiles and local pages. For a command such as a script, use trusted inputs because Tavu runs the program repeatedly.

## Build a standalone executable

Install the Xcode command line tools. Run the following on an Apple Silicon Mac with an ARM64 Python installation.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyinstaller==6.22.3
.venv/bin/python scripts/native.py --bundle
codesign --verify dist/tavu-macos-arm64
dist/tavu-macos-arm64 doctor
.venv/bin/python -m unittest discover -s tests -p test_darwin.py
```

The local build uses an ad hoc signature and has no Apple notarization. The executable bundles Python and a native launcher for Chrome's DevTools pipes. The Linux ELF optimizer, glibc settings, PSS sampling and service probes are unavailable on macOS. Foreground commands report peak RSS from wait4. Generic Mach-O programs can be measured. Tavu leaves their machine code intact.

## Run the patched browser

After compiling Chromium, use the [desktop launcher instructions](build.md#launch-a-local-tavu-chromium-build) to create a dedicated profile. The launcher requires a separate Chromium build. The Tavu CLI bundle contains the patch and the tools to manage it.

## Chrome 159 on Apple Silicon

Each row compares default Chrome with `--renderer-process-limit=6`. The table shows medians of sampled peak physical footprint. Tavu also checks time, CPU and switching before choosing a launcher.

| Tabs / sites | Rounds | Default | Six-renderer setting | Selected |
| --- | ---: | ---: | ---: | --- |
| [1 / 1](../benchmarks/macos/tabs-1-1.json) | 6 | 221.5 MiB | 209.7 MiB | Default |
| [24 / 3](../benchmarks/macos/tabs-24-3.json) | 8 | 843.6 MiB | 516.8 MiB | Six-renderer setting |
| [24 / 24](../benchmarks/macos/tabs-24-24.json) | 6 | 839.3 MiB | 817.9 MiB | Default |

With 24 tabs on three sites, median CPU time fell from 3.045 to 1.662 seconds and measured page readiness time fell from 527 to 472 ms. Median startup rose from 309 to 322 ms. With one tab, switching rose from 35.2 to 41.8 ms. Chrome can exceed the requested process limit for site isolation.

The test sampled the browser and its descendants every 250 ms during a two-second settling window. macOS reports physical footprint through libproc. Linux reports anonymous RSS, so compare results within each platform. CPU counters use the host Mach timebase. Short spikes can fall between samples.

These headless runs used a development snapshot reporting version 0.1.0. They measure stock Chrome on synthetic pages. The [patched Chromium results](renderer-release.md) cover a separate build and workload.
