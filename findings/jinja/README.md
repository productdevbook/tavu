# pallets/jinja · confirmed

[15206881c006](https://github.com/pallets/jinja/tree/15206881c006c79667fe5154fe80c01c65410679) · BSD-3-Clause · `src/jinja2/environment.py` · `getattr`

Environment.getattr catches AttributeError before reading a dictionary key. Use a default on exact dictionaries, preserving attribute priority and the subclass path. 320,000 lookups for two absent attribute names across 160,000 distinct records. No repeated identical record/name pair.

At 4×, median wall time went from 363.81 to 239.82 ms (-34.08%, 7/7 faster). Peak RSS went from 105584 to 105496 KiB (-0.08%). Both suites reported 909 passed. Both separate outputs matched.

Related [#2229](https://github.com/pallets/jinja/issues/2229) concerned a different lookup in _PassArg. No matching fix found. Product names and prices only. Object attributes and subclasses may behave differently in performance.

Apply `git apply /path/to/fix.patch` at the pinned revision. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh jinja
```

[Raw samples and test results](finding.json)
