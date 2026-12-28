# How much memory did Chromium release?

We compiled Chromium 159.0.8154.113 for Apple Silicon with the initial tab budget patch from commit `fe15865`. This build passed a two-tab smoke test. The experiments below used headless Chromium and disposable profiles on one Mac. Each column averages two trials. Treat the results as exploratory.

## Automatic discards with twelve background tabs

In the [original experiment](../benchmarks/macos/tab-budget), we compared the same binary with the tab budget disabled, enabled, enabled and disabled. Memory Saver was on for all four runs. Each run waited 705 seconds before returning to all twelve pages.

| Metric | Budget off | Budget on |
| --- | ---: | ---: |
| Physical footprint, median over the final 30 seconds | 624.9 MiB | 624.6 MiB |
| Browser processes at end of idle period | 20 | 20 |
| CPU time while idle | 6.39 s | 5.72 s |
| Median return time | 101.5 ms | 82.1 ms |
| Pages reporting a discard on return | 0 | 12 |
| Pages with a new document title on return | 0 | 12 |

The memory difference was 0.05%. CPU time increased in one pair and fell in the other. The original measurements did not identify why processes stayed alive or when each document reloaded. All twelve pages reported a discard although the budget aims to leave six pages loaded. The revised [selector](chromium-patch.md) checks Chromium’s discarded state when counting idle tabs. These measurements predate that change.

## Explicit discards with four background tabs

The [second experiment](../benchmarks/macos/renderer-release) disabled the tab budget throughout. A temporary extension asked Chromium to discard exactly four background tabs loaded from the local test server. In the two middle trials we also disabled `TransientKeepAlivePolicy`. We sampled once per second for five seconds and checked each page after reactivation.

| Metric | Default retention | Retention disabled |
| --- | ---: | ---: |
| Physical footprint before discard | 450.9 MiB | 450.0 MiB |
| Physical footprint, median of last three samples | 443.6 MiB | 312.6 MiB |
| Renderer processes before and after | 11 → 11 | 11 → 7 |
| Median return time | 50.8 ms | 101.7 ms |
| Reloads | 4 | 4 |

In both default trials Chromium's histogram recorded four skipped shutdowns. Delay reason 7 means [pending reuse](https://chromium.googlesource.com/chromium/src/+/d5259508ce2741a8a95a777bc5322901f84ffbf2/content/browser/renderer_host/render_process_host_impl.h). With retention disabled, Chromium reported four successful shutdowns per trial. The browser used 29.5% less memory after explicit discards, and the median time to return roughly doubled. This tradeoff is why Tavu leaves the browser's retention policy unchanged by default.

## Automatic discards with transient retention disabled

We repeated the [twelve-tab test](../benchmarks/macos/tab-budget-release) with `TransientKeepAlivePolicy` disabled in all four trials. The initial patched Chromium build ran with the budget on, off, off and on. These records predate per-trial binary hashes and the revised idle-tab count. The comparison isolates the effect of the tab budget with retention disabled. Both arms use the same headless build and synthetic local pages.

| Metric | Budget off | Budget on |
| --- | ---: | ---: |
| Physical footprint, median over the final 30 seconds | 628.8 MiB | 426.6 MiB |
| Browser processes at end of idle period | 20 | 14 |
| CPU time while idle | 4.78 s | 5.08 s |
| Median return time, all tabs | 101.7 ms | 94.4 ms |
| Median return time, discarded and reloaded tabs | — | 92.1 ms |
| Median return time, retained tabs | 101.7 ms | 105.7 ms |
| Return delta, discarded minus retained | — | −13.6 ms |
| Reloads out of twelve tabs | 0 | 6 |

The budget reduced memory by 32.2% on average. The two paired reductions were 33.0% and 31.3%. Chromium recorded six successful renderer shutdowns in each enabled trial. Idle CPU time increased by 6.1% on average, with opposite directions in the two pairs. The combined return statistic includes six discarded and reloaded tabs and six retained tabs in each enabled trial. Separating them gives 92.1 ms for discarded tabs and 105.7 ms for retained tabs, a nominal −13.6 ms delta. A reload appearing faster shows that sequential activation, target lookup, DevTools attachment and page order confound this measurement; it does not demonstrate that reloading improves latency or estimate a causal reload cost. Individual returns reached 165 ms. Two runs per arm give limited evidence about latency, particularly for network-dependent pages. The [desktop launcher](build.md#launch-a-local-tavu-chromium-build) offers this retention setting as an explicit option.

## Reproduce

Run these commands from the repository root with a patched developer build that accepts unpacked extensions. Choose new output directories. The explicit test creates the extension inside a temporary directory, uses a new profile and restricts discard requests to the exact fixture URLs.

```sh
browser=/path/src/out/Tavu/Chromium.app
python3 scripts/bench_renderer_release.py "$browser" explicit
python3 scripts/summarize_tab_budget.py explicit
python3 scripts/bench_tab_budget.py "$browser" automatic --release-renderers
python3 scripts/summarize_tab_budget.py automatic
```

New experiment archives record the SHA-256 of the resolved Chromium executable and, on macOS, the browser framework containing the engine. Both benchmark scripts check these files before the experiment and after each trial. The summary accepts legacy archives where all four trials predate this field, but rejects mixed, malformed or different hashes. It also rejects unsupported memory metric names, non-finite or non-positive return durations and memory measurements, invalid or non-increasing sample timelines, final memory windows shorter than 20 seconds, invalid or decreasing cumulative CPU endpoints, invalid browser or renderer process counts, non-boolean return states and automatic trials whose reported discard or reload totals disagree with the individual returns. Explicit discard trials require every requested tab to report both a discard and a reload on return. This prevents two builds with the same Chromium version string from entering one comparison. Keep the source revision alongside the archive because the executable digest identifies bytes, not the source commit.

The last comparison disables transient retention in both arms. Only the tab budget changes. It runs with the budget on, off, off and on. Each trial records Chromium shutdown histograms before activation. HTTP requests include timestamps relative to fixture readiness. A cached page can reload without a new HTTP request, so the return checks also read `document.wasDiscarded`, compare unique document titles and verify restored content. Return timing includes target lookup, activation, DevTools attachment and two animation frames.

To recompute a table, pass `benchmarks/macos/tab-budget`, `benchmarks/macos/renderer-release` or `benchmarks/macos/tab-budget-release` to the summary script.
