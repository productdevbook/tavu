# JSON copies of local record arrays

The [aggregation example](../example/aggregate.cjs) creates a fresh array every 2,048 records. It then copies the array using `JSON.parse(JSON.stringify(values))` and totals costs across 512 groups. The `owned-json` rule tries reusing records in this example. The final JSON output is preserved.

## When does it apply?

Tavu first looks in the syntax tree for three consecutive steps in the same block.

1. A `const` declaration creates an empty array.
2. The last statement of a `for` or `for…of` loop appends a fresh object to the array. The object contains up to 12 uniquely named data fields. Computed keys, methods, accessors and spread are excluded.
3. `JSON.stringify` and `JSON.parse` copy the array without custom converters. Files using the array name outside these three locations are skipped.

Generated code checks each group at runtime. It uses the original array if all fields are strings, booleans, `null` or finite numbers other than negative zero. For values such as nested objects, `undefined`, `NaN`, infinity, negative zero or `BigInt`, **the entire group** goes through the original JSON operation. This preserves behavior for missing fields, zero, `null` and errors. The extra check can cost time on ineligible groups.

The rule assumes standard JavaScript built-ins. Equivalence is not guaranteed in applications that dynamically modify prototypes or built-ins. `--no-source` disables source rewrites. The original file stays unchanged.

## Experiment

On Linux x86-64 Node.js v24.22.1 and Bun 1.5.0 ran separately on logical processors 0–3. Measured inputs had 250,000 and 850,000 records. We also checked output with 0, 1, 2,047, 2,048 and 2,049 records. In a separate check original and rewritten outputs matched in both runtimes at 14 selected record counts between 0 and 16,385.

```bash
for runtime in node bun; do
  taskset -c 0-3 ./tavu optimize -o "new-$runtime" --runs 5 --confirm-runs 5 \
    --tree-ms 5 --cases example/aggregate-cases.json \
    --verify-cases example/aggregate-verify.json -- "$runtime" example/aggregate.cjs
  ./tavu verify "new-$runtime"
done
```

Use processor numbers appropriate for your machine. Other local jobs ran during measurement. PSS includes each process’s share of shared pages. Sampling every five milliseconds can miss brief peaks. Results are specific to this workload.


## Confirmation runs

The values below are medians of five fresh measurements after initial screening. They show original command → leading first-stage candidate.

| Runtime | Records | Time (ms) | CPU (ms) | Peak PSS (MiB) | Peak RSS (MiB) | Joint gains |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 250,000 | 437.4 → 183.4 | 241.4 → 121.2 | 19.6 → 17.4 | 60.7 → 57.6 | 5/5 |
| Node.js | 850,000 | 1,223.5 → 444.2 | 685.0 → 187.7 | 27.5 → 17.6 | 68.5 → 58.0 | 5/5 |
| Bun | 250,000 | 192.4 → 165.0 | 127.1 → 103.9 | 37.8 → 31.5 | 40.2 → 34.2 | 3/5 |
| Bun | 850,000 | 706.0 → 326.2 | 343.3 → 227.5 | 44.2 → 33.3 | 46.6 → 36.1 | 5/5 |

The [Node.js measurement](../benchmarks/aggregate-node.json) selected only the source change. At 850,000 records time fell 63.7%, CPU time 72.6% and peak PSS 36.1%. Time and peak PSS fell together in all five paired runs for both inputs.

In the [Bun measurement](../benchmarks/aggregate-bun.json) the source change with `--smol` passed the first stage. In the second stage at 250,000 records time and peak PSS fell together in only three of five paired runs. At least four were required, so Tavu kept the original Bun command.
