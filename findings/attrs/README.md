# python-attrs/attrs · confirmed

[3dca08ce5bbe](https://github.com/python-attrs/attrs/tree/3dca08ce5bbe673d7df25f44f3dda92505d1043d) · MIT · `src/attr/_funcs.py` · `asdict`

asdict checks for attrs metadata even on exact str and int values. Assign those scalars directly after applying any serializer. 240,000 has calls, only three arguments (str, int, list), 80,000 each.

At 4×, median wall time went from 253.89 to 212.00 ms (-16.50%, 6/7 faster). Peak RSS went from 13528 to 13436 KiB (-0.68%). Both suites reported 1338 passed, 8 skipped, 1 xfailed. Both separate outputs matched.

Upstream merged a broader atomic path in [#1463](https://github.com/python-attrs/attrs/issues/1463). [#1667](https://github.com/python-attrs/attrs/issues/1667) also covers fields and was closed without merging. Check for #1463 before applying. This workload has no custom filter or serializer.

Apply `git apply /path/to/fix.patch` at the pinned revision. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh attrs
```

[Raw samples and test results](finding.json)
