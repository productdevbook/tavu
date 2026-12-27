# fastify/fast-json-stringify · rejected

[5889e630be5d](https://github.com/fastify/fast-json-stringify/tree/5889e630be5db30942f87a6211953644273f78a4) · MIT · `lib/serializer.js` · `asString`

asString scans short strings and slices around quotes. Tried delegating primitive strings shorter than 42 units to JSON.stringify. 1,200,000 encodes over 100 rows, each repeated 12,000 times. A diagnostic V8 run without TurboFan inlining at 100 us attributed 91 samples (2.45%) to asString and 387 (10.43%) to generated anonymous0.

At 4×, median wall time went from 304.23 to 289.91 ms (-4.71%, 4/7 faster). Peak RSS went from 64700 to 64436 KiB (-0.41%). Both suites reported 447 passed, tsd passed. Both separate outputs matched.

Merged [#592](https://github.com/fastify/fast-json-stringify/issues/592) and [#946](https://github.com/fastify/fast-json-stringify/issues/946) address string serialization. Only four time wins. The default profile largely attributes inlined work to the driver. Output writing is part of the load.

No patch retained. The command reproduces the baseline profile and tests only. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh fast-json-stringify
```

[Raw samples and test results](finding.json)
