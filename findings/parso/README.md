# davidhalter/parso · confirmed

[744f2ac39e56](https://github.com/davidhalter/parso/tree/744f2ac39e56ee5b20e5a8da100c483409e49342) · MIT+PSF · `parso/parser.py` · `_add_token`

_add_token catches KeyError on ordinary transition misses. Use dict.get and keep the final-state and recovery branches. 54,001 token additions and 348,000 stack pops. Positions vary, so tokens are not identical calls.

At 4×, median wall time went from 337.75 to 301.24 ms (-10.81%, 7/7 faster). Peak RSS went from 32168 to 32020 KiB (-0.46%). Both suites reported 1337 passed, 14 failed (same test IDs). Both separate outputs matched.

Closed [#73](https://github.com/davidhalter/parso/issues/73) discusses Cython, not transition lookup. All baseline failures were in test_python_exception_matches. Round-trip source equality alone cannot establish tree equality.

Apply `git apply /path/to/fix.patch` at the pinned revision. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh parso
```

[Raw samples and test results](finding.json)
