# How much memory did Chromium release?

We compiled Chromium 159.0.8154.113 for Apple Silicon with the initial tab budget patch from commit `fe15865`. This build passed a two-tab smoke test. Both experiments below used headless Chromium and disposable profiles on one Mac. Each column averages two trials. Treat the results as exploratory.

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

## Reproduce

Run these commands from the repository root with a patched developer build that accepts unpacked extensions. Choose new output directories. The explicit test creates the extension inside a temporary directory, uses a new profile and restricts discard requests to the exact fixture URLs.

```sh
browser=/path/src/out/Tavu/Chromium.app
python3 scripts/bench_renderer_release.py "$browser" explicit
python3 scripts/summarize_tab_budget.py explicit
python3 scripts/bench_tab_budget.py "$browser" automatic --release-renderers
python3 scripts/summarize_tab_budget.py automatic
```

New experiment archives record the SHA-256 of the resolved Chromium executable and, on macOS, the browser framework containing the engine. Both benchmark scripts check these files before the experiment and after each trial. The summary accepts legacy archives where all four trials predate this field, but rejects mixed, malformed or different hashes. This prevents two builds with the same Chromium version string from entering one comparison. Keep the source revision alongside the archive because the executable digest identifies bytes, not the source commit.

The last comparison disables transient retention in both arms. Only the tab budget changes. It runs with the budget on, off, off and on. Each trial records Chromium shutdown histograms before activation. HTTP requests include timestamps relative to fixture readiness. A cached page can reload without a new HTTP request, so the return checks also read `document.wasDiscarded`, compare unique document titles and verify restored content. Return timing includes target lookup, activation, DevTools attachment and two animation frames.

To recompute the two tables, pass `benchmarks/macos/tab-budget` or `benchmarks/macos/renderer-release` to the summary script.
