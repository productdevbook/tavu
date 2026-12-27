# msiemens/tinydb · confirmed

[10644a0e07ad](https://github.com/msiemens/tinydb/tree/10644a0e07ad180c5b756aba272ee6b0dbd12df8) · MIT · `tinydb/queries.py` · `<lambda>`

Query._generate_test wraps runner in a lambda that only forwards its argument. Pass runner directly. 600,000 wrapper calls and 600,000 corresponding runner calls. Each document is tested against 25 distinct predicates.

At 4×, median wall time went from 130.53 to 121.16 ms (-7.17%, 6/7 faster). Peak RSS went from 23600 to 23524 KiB (-0.32%). Both suites reported 203 passed, 1 skipped. Both separate outputs matched.

Closed [#595](https://github.com/msiemens/tinydb/issues/595) proposed orjson for storage. No matching runner proposal found. MemoryStorage excludes disk latency. No repeated query cache hits.

Apply `git apply /path/to/fix.patch` at the pinned revision. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh tinydb
```

[Raw samples and test results](finding.json)
