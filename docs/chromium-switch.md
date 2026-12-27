# Chrome tab loading and switching

Tavu now checks how quickly a background tab responds when activated. A candidate must keep median switch time at or below the original median, alongside the existing requirements for loading time, CPU, memory and wins in paired runs. Tavu also tries `--process-per-site` when multiple tabs share a site.

## Local measurements

Chrome for Testing 156.0.8078.4 ran headless on Linux with GPU acceleration disabled, a fresh profile per launch, and no Tavu extension. Each of the 24 local pages touched 8 MiB of typed array memory and created 300 paragraphs. The host was shared and busy. The two archives carry the development version label dev.24 used during testing. The changes ship in dev.25.

| Sites | Renderer option | Startup (ms) | All tabs ready (s) | CPU (s) | Peak anonymous RSS (MiB) | Switch (ms) |
|---:|---|---:|---:|---:|---:|---:|
| 3 | Default | 784 | 2.307 | 4.335 | 1,140.6 | 134.6 |
| 3 | Limit 6 | 859 | 1.872 | 3.075 | 642.5 | 117.8 |
| 3 | Limit 10 | 793 | 1.875 | 3.345 | 739.4 | 129.4 |
| 3 | Per site | 794 | 1.816 | 3.150 | 639.0 | 142.1 |
| 24 | Default | 755 | 2.208 | 4.290 | 1,141.0 | 122.0 |
| 24 | Limit 6 | 733 | 2.050 | 4.190 | 1,098.9 | 127.4 |
| 24 | Limit 10 | 828 | 2.274 | 4.165 | 1,097.0 | 122.1 |

In [eight rounds on three sites](../benchmarks/chromium/switch/24-3.json), Tavu selected the six-renderer target. All pages became ready 18.87% sooner, CPU time fell 29.07%, sampled anonymous RSS fell 43.67%, and switching took 12.46% less time. The first browser response took 9.45% longer. The per-site option loaded the pages fastest but slowed switching by 5.56%.

In [six rounds on 24 sites](../benchmarks/chromium/switch/24-24.json), Tavu kept the original. The six-renderer target reduced time to readiness by 7.15% but slowed switching by 4.39%. Chrome can exceed a renderer target. The target does not cap the number of processes in the browser tree.

## Measurement boundaries

Commands rotated between rounds. Values are medians. Startup ends at the first browser version response. Time to readiness includes startup and ends when every tab reports its expected title. Each document adds a unique marker so that a reload after readiness invalidates the run.

Tavu samples the browser process tree at readiness and approximately every 250 ms for two seconds. CPU time is cumulative through this period. Anonymous RSS is the largest observed tree sum during this window. It can count shared pages more than once and excludes peaks during startup and switching.

After sampling, Tavu activates the first, middle and last test tabs. It checks the URL, document identity, visibility, load state, DOM count and array contents. Each switch is timed from the activation request through the second animation frame callback, including DevTools communication. Each run contributes its median switch time. The test does not measure physical display latency, live websites or normal desktop browsing.

## Reproduction

Use an installed Chrome or Chromium executable. Both commands require fresh output directories.

```sh
./tavu optimize --tabs 24 --sites 3 --runs 8 --settle 2 --timeout 60 -o chrome-three -- /path/to/chrome
./tavu optimize --tabs 24 --sites 24 --runs 6 --settle 2 --timeout 60 -o chrome-distinct -- /path/to/chrome
./tavu verify chrome-three
./tavu verify chrome-distinct
```

## Chromium source patch

The separate Memory Saver patch keeps up to six pending pointers and four sorted candidates while scanning the graph. It skips eligibility checks for pages too recent to enter a full batch. Protected tabs count toward the budget and remain protected. Equal timestamps preserve traversal order.

The patch applied and reversed cleanly on the two policy files from Chromium revision `4cb81f66587504ba944af308d98bd9d21b2cb335`. The C++ test compares the selection against a stable full sort on 500 synthetic inputs. In a separate oldest-first case with 1,000 eligible pages, the policy checked eligibility four times. Reverse ordering can still require checking every page.

A full Chromium build remains unverified. The Chrome measurements above used the stock executable and cannot establish the impact of the source patch.
