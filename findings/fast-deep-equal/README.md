# epoberezkin/fast-deep-equal · confirmed

[d807ffc5013e](https://github.com/epoberezkin/fast-deep-equal/tree/d807ffc5013e710deb1c63d463a03f729bcd144d) · MIT · `src/index.jst` · `equal`

equal enters recursion even for strictly identical property values. Read each side once and recurse only on inequality. 32,000 page comparisons alternate two input states. All 100 objects are visited in reverse order, so 9,552,000 of 9,568,000 property comparisons are strict matches.

At 4×, median wall time went from 291.43 to 276.86 ms (-5.00%, 5/7 faster). Peak RSS went from 55320 to 55288 KiB (-0.06%). Both suites reported 626 passed, lint and TypeScript passed. Both separate outputs matched.

Open [#158](https://github.com/epoberezkin/fast-deep-equal/issues/158) proposes broader changes to helpers and key iteration. The workload has plain objects, no getters or React elements. Console output accounts for 34.05% of samples. Rebuild generated files.

Apply `git apply /path/to/fix.patch` at the pinned revision. Run `npm run build` afterwards. From the [Tavu trial](../../scripts/ecosystem/README.md) root inside a fresh credential-free Namespace container, run

```sh
bash scripts/ecosystem/reproduce.sh fast-deep-equal
```

[Raw samples and test results](finding.json)
