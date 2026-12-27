# pallets/markupsafe · rejected

[28ace20b140d](https://github.com/pallets/markupsafe/tree/28ace20b140d15c083e1cbc163ee6b7778ba098c) · BSD-3-Clause · `src/markupsafe/__init__.py` · `format_field`

format_field probes HTML methods and formats plain strings even with an empty spec. Tried escaping exact strings directly for empty specs. 160,000 fields, including 80,000 strings with 50 distinct values and empty specs, each repeated 1,600 times.

At 4×, median wall time went from 270.19 to 264.16 ms (-2.23%, 5/7 faster). Peak RSS went from 11256 to 11140 KiB (-1.03%). Both suites reported 78 passed. Both separate outputs matched.

No match for format_field. [#522](https://github.com/pallets/markupsafe/issues/522) targets striptags. C extension enabled. Neither median reached 3%.

No patch retained. The command reproduces the baseline profile and tests only. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh markupsafe
```

[Raw samples and test results](finding.json)
