# python-hyper/h11 · rejected

[1c5b07581f05](https://github.com/python-hyper/h11/tree/1c5b07581f058886c8bdd87adababd7d959dc7ca) · MIT · `h11/_connection.py` · `_process_event`

_process_event repeatedly reads type(event). Reused it for membership and dispatch while preserving direct Request checks for narrowing. 24,000 events with eight type(event) evaluations per event in this client-to-server path, 168,000 repeated evaluations.

At 4×, median wall time went from 193.08 to 194.38 ms (+0.67%, 3/7 faster). Peak RSS went from 12920 to 12916 KiB (-0.03%). Both suites reported 78 passed, mypy passed on _connection.py. Both separate outputs matched.

No matching proposal found for _process_event performance. Fresh connections only. The type-safe revision missed both thresholds.

No patch retained. The command reproduces the baseline profile and tests only. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh h11
```

[Raw samples and test results](finding.json)
