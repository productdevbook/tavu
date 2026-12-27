# pallets/itsdangerous · rejected

[096c8d42545d](https://github.com/pallets/itsdangerous/tree/096c8d42545d3b68ea21a4f890fb2b2d8979c0bd) · BSD-3-Clause · `src/itsdangerous/encoding.py` · `want_bytes`

want_bytes checks whether already encoded inputs are strings. Tried returning exact bytes immediately. 144,002 calls with 64,004 distinct typed argument tuples, hence 79,998 repeats.

At 4×, median wall time went from 466.75 to 523.30 ms (+12.12%, 3/7 faster). Peak RSS went from 15836 to 15856 KiB (+0.13%). Both suites reported 297 passed. Both separate outputs matched.

Search for want_bytes found API discussions such as [#110](https://github.com/pallets/itsdangerous/issues/110), no matching speed change. Serialization and compression are included. The extra branch coincided with a time regression.

No patch retained. The command reproduces the baseline profile and tests only. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh itsdangerous
```

[Raw samples and test results](finding.json)
