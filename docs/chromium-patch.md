# Chromium Memory Saver selector

The [patch](../chromium.patch) checks hidden, loaded, idle tabs with a primary main frame every 30 seconds while desktop Memory Saver is enabled. Every such tab counts toward the six-tab budget, including protected tabs. The selector requests at most four discards and never more than the excess above six.

The selector ranks the four oldest tabs by the time their visibility last changed. It calls Chromium’s proactive eligibility policy in that order. If protected tabs leave gaps, a second graph pass finds the oldest eligible replacements. Equal timestamps preserve graph traversal order. The selector checks each page at most once per scan and passes the selected pages to Chromium with recent visibility protection enabled.

## What changed

With 1,000 eligible synthetic tabs, the previous selector made 1,000 eligibility calls when the graph visited newest tabs first. The revised selector made four. Both made four when visiting oldest tabs first. When every tab was protected, both made 1,000 calls and selected no pages.

The second pass adds traversal work when the oldest batch cannot fill the requested slots. These counts measure calls to the policy from the selector. They exclude any checks performed by Chromium’s discard helper. Browser CPU, RAM and tab switching costs remain unmeasured for this patch.

## Verification

Run the [C++ test](../tests/selector.cpp) from the repository root with Python and a C++20 compiler installed.

```sh
python3 -m unittest discover -s tests -p test_tavu.py -k chromium_selector
```

The test extracts the patched method, runs it against mock graph objects and compares the exact ordered output with an independent stable sort. Cases include 1,000 randomized graphs, tied timestamps, hidden and visible pages, missing main frames, loading pages, non-tab pages and protected tabs. See the [build instructions](build.md#chromium) for applying and reversing the patch in a Chromium checkout.
