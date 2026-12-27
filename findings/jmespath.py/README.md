# jmespath/jmespath.py · confirmed

[e600d11e5d4e](https://github.com/jmespath/jmespath.py/tree/e600d11e5d4e90b0d7f67882756fffc90a52eb36) · MIT · `jmespath/visitor.py` · `visit`

Visitor.visit unpacks positional and keyword arguments even for a single value. Call the cached handler directly in that case, retaining the generic fallback. 880,002 visits. The same comparator and literal nodes each run 160,000 times with different records.

At 4×, median wall time went from 433.97 to 341.82 ms (-21.23%, 7/7 faster). Peak RSS went from 75628 to 75680 KiB (+0.07%). Both suites reported 998 passed, 1 skipped. Both separate outputs matched.

Open [#362](https://github.com/jmespath/jmespath.py/issues/362) also targets dispatch with a fixed signature. One compiled filter and projection. Hypothesis produced 17 warnings before and 14 after, with identical test outcomes.

Apply `git apply /path/to/fix.patch` at the pinned revision. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh jmespath.py
```

[Raw samples and test results](finding.json)
