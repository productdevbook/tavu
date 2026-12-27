# Chromium Memory Saver selector

The [patch](../chromium.patch) checks hidden, loaded, idle tabs with a primary main frame every 30 seconds while desktop Memory Saver is enabled. The selector excludes pages already marked discarded by Chromium, even when their main frame and loaded state remain present. Protected tabs still count toward the six-tab budget. The selector requests at most four discards and never more than the excess above six.

The selector ranks the four oldest tabs by the time their visibility last changed. It calls Chromium’s proactive eligibility policy in that order. If protected tabs leave gaps, a second graph pass finds the oldest eligible replacements. Equal timestamps preserve graph traversal order. The selector checks each page at most once per scan and passes the selected pages to Chromium with recent visibility protection enabled.

## What changed

With 1,000 eligible synthetic tabs, the previous selector made 1,000 eligibility calls when the graph visited newest tabs first. The revised selector made four. Both made four when visiting oldest tabs first. When every tab was protected, both made 1,000 calls and selected no pages.

The second pass adds traversal work when the oldest batch cannot fill the requested slots. These counts measure calls to the policy from the selector. They exclude any checks performed by Chromium’s discard helper. The [Apple Silicon measurements](renderer-release.md) cover the full browser.

## Verification

Run the [C++ test](../tests/selector.cpp) from the repository root with Python and a C++20 compiler installed.

```sh
python3 -m unittest discover -s tests -p test_tavu.py -k chromium_selector
```

The test extracts the patched method, runs it against mock graph objects and compares the exact ordered output with an independent stable sort. Cases include 1,000 randomized graphs, tied timestamps, hidden and visible pages, missing main frames, loading pages, non-tab pages and protected tabs. A repeated-scan test keeps the main frame and loaded state on twelve initially idle pages. Marking each selected page discarded must produce batches of four, two, zero and zero. See the [build instructions](build.md#chromium) for applying and reversing the patch in a Chromium checkout.

## Compare the same build with and without the tab budget

The patched desktop build enables the `TavuTabBudget` feature by default. Memory Saver must also be on. Launch with `--disable-features=TavuTabBudget` to keep Chromium's ordinary discard timers and turn off the extra timer. Use a separate profile for each process.

The Chromium 159 desktop eligibility policy protects recently visible tabs for [ten minutes](https://chromium.googlesource.com/chromium/src/+/d5259508ce2741a8a95a777bc5322901f84ffbf2/chrome/browser/performance_manager/policies/discard_eligibility_policy.h). The first check after a tab becomes eligible can take another 30 seconds. The short `optimize` benchmark measures startup, loading and switching. Use the longer test below for discards.

```sh
python3 scripts/bench_tab_budget.py /path/src/out/Tavu/Chromium.app tab-budget-results
```

On Linux, use the path to `out/Tavu/chrome`. Use a binary built with this patch. Stock Chrome may silently ignore unknown feature names. Add `--smoke` to check the harness with a one-second wait per condition. A smoke run provides no evidence of memory savings.

The full experiment runs four fresh profiles with the feature off, on, on and off. Each run requests Memory Saver at medium aggressiveness, loads twelve background pages on distinct local sites, then samples the browser process tree every five seconds for 705 seconds. All twelve pages are activated in creation order after sampling. Each JSON file records the median memory during the last 30 seconds, the time to return to each tab, `document.wasDiscarded`, changes to the page's unique title and the resource samples. A changed title indicates a reload. The harness also verifies restored page content. Compare the two pairs separately and report reload costs alongside any drop in memory. A run with zero discards cannot establish a saving from discarding tabs.

## Tested source revisions

The patch applied and reversed byte-for-byte on the two policy files from [Chromium 159.0.8154.113](https://chromium.googlesource.com/chromium/src/+/d5259508ce2741a8a95a777bc5322901f84ffbf2) and [4cb81f6](https://chromium.googlesource.com/chromium/src/+/4cb81f66587504ba944af308d98bd9d21b2cb335). The selector tests cover both versions of the visibility timestamp API. Patch checks do not establish that a complete browser builds or runs.
