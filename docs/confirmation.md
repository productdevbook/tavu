# Confirming the initial selection with fresh measurements

For commands or file-producing jobs, `--confirm-runs N` compares a candidate that passed the first stage with the original again. N must be at least three. The second stage is off by default. Server experiments use `--sustain-seconds`. Browser experiments use their own measurement procedure.

The second stage uses the same timing inputs. Execution order alternates for each input. New measurements exclude first-stage time and memory values. Every run compares output and error streams, plus the output file for file-producing jobs, with the initial references. This does not prove correctness on new inputs. Use `--verify-cases` for different inputs.

For each input median time and peak memory must fall at least 3% and CPU time must not rise. Both time and memory must fall in at least two thirds of paired runs. If initial selection has no winner, processing stops. If second-stage performance falls short, Tavu keeps the original command. If output changes in the second stage, the operation fails and publishes no bundle. `tavu verify` checks medians, comparisons and decisions for both stages against raw measurements.

## Testing the next candidate

`--confirm-runs 5 --confirm-limit 2` tests the best two candidates meeting all first-stage criteria in order. The default limit is one. If the first candidate fails performance checks, the second gets fresh measurements alongside the original. Search stops on confirmation. Output changes cause an error. JSON and HTML reports include all attempts. `verify` checks candidate order, limit, run count, stopping decision and raw data.

In the [Bun recheck](../benchmarks/aggregate-bun-recheck.json) only `source+bun-smol` passed the first stage. During confirmation time and PSS fell together in 5/5 paired runs at 250,000 records and 4/5 at 850,000. On the large input time fell from 219.4 ms to 160.2 ms and peak PSS from 43.0 MiB to 32.7 MiB. In the [previous experiment](json-copy.md) the smaller input achieved 3/5 and Tavu kept the original command. This shows run-to-run variability. The new candidate limit did not lead to testing a second candidate here.

## JavaScript array copying example

The [sample function](../example/rows.cjs) copies the entire array again on each insertion. When Tavu recognizes this pattern it appends to the local array using `push`. This source change won with `MALLOC_ARENA_MAX=2` for [Node.js](../benchmarks/confirm-node.json) and `--smol` for [Bun](../benchmarks/confirm-bun.json). The gain belongs to this specific loop and selected settings together. This experiment cannot isolate individual settings’ contributions.

The medians of five fresh measurements after initial selection with five repetitions appear in original → selected version order. For both inputs and runtimes, elapsed time and sampled PSS fell in all five paired runs.

| Runtime | Records | Time (ms) | CPU (ms) | Peak PSS (MiB) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| Node.js | 11,000 | 447.0 → 89.4 | 262.6 → 48.7 | 52.7 → 12.0 | 93.6 → 53.6 |
| Node.js | 16,000 | 2,417.5 → 94.5 | 1,235.9 → 50.3 | 85.3 → 13.3 | 125.1 → 53.9 |
| Bun | 11,000 | 397.6 → 19.3 | 257.6 → 14.5 | 50.9 → 7.9 | 62.4 → 19.9 |
| Bun | 16,000 | 963.1 → 31.0 | 501.6 → 16.0 | 59.2 → 8.9 | 68.6 → 19.9 |

On Linux x86-64 we allocated two logical processors to Node.js v24.22.1 and four to Bun 1.5.0. Other local jobs were running. Compare each runtime with its own original. PSS divides shared pages among processes. Sampling every 10 ms may miss peaks on short jobs. We also show peak RSS recorded by the operating system for this reason.

```bash
taskset -c 10-11 ./tavu optimize -o new-node --runs 5 --confirm-runs 5 --tree-ms 10 --cases example/rows-cases.json -- node example/rows.cjs
taskset -c 6-9 ./tavu optimize -o new-bun --runs 5 --confirm-runs 5 --tree-ms 10 --cases example/rows-cases.json -- bun example/rows.cjs
./tavu verify new-node
./tavu verify new-bun
```

Adjust processor lists for your machine. Different combined candidates may win depending on the pilot result.
