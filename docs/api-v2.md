# Node.js and Bun in the Tavu 2.0 development build

In the array copying example Tavu selected the same JavaScript change for Node.js and Bun. Successful requests per second rose by a factor of 44.8 on Node.js and median peak PSS fell 59%. Bun throughput rose by a factor of 65.3. **Bun showed no memory savings under sustained load.** Median peak PSS rose 0.6% and peak RSS rose 7%.

Both runtimes kept the original command for the products API. Differences in those rows come from running the same command at different times. The array test gains are specific to code that copies an entire array at every step.

## Independent load test

The [raw data](../benchmarks/api-v2.json) covers 32 runs and 2,186,960 correct responses. There were no HTTP or body verification errors. Each row covers four separate five-second runs. Throughput includes time for the last requests sent to finish. Memory figures cover the server.

| Test | Runtime | Selection | Successful requests | Requests/s | Median peak PSS (MiB) | Peak RSS (MiB) |
|---|---|---|---:|---:|---:|---:|
| Products | Node.js | Original | 298,458 | 14,919.2 | 29.87 | 74.61 |
| Products | Node.js + Tavu | release | 305,040 | 15,246.9 | 31.56 | 75.63 |
| Products | Bun | Original | 395,685 | 19,781.7 | 66.63 | 69.47 |
| Products | Bun + Tavu | release | 392,593 | 19,622.7 | 66.12 | 70.63 |
| Array | Node.js | Original | 8,224 | 407.9 | 87.51 | 132.37 |
| Array | Node.js + Tavu | source | 365,850 | 18,288.8 | 35.84 | 79.72 |
| Array | Bun | Original | 6,403 | 317.4 | 70.64 | 73.47 |
| Array | Bun + Tavu | source | 414,707 | 20,730.5 | 71.04 | 78.62 |

## Settings selection and sustained load

In Bun’s array test, PSS fell from 61.2 MiB to 43.5 MiB during selection with a fixed 400 requests. Under five seconds of load the rewritten version handled many more requests and the savings did not recur. Tavu selects on a fixed amount of work. The fixed-duration load test runs separately and does not change automatic selection.

In both runtimes the [sample server](../example/server.cjs) loop changed from `records = [...records, i * 19 % 23]` to `records.push(i * 19 % 23)`. V1 treated Bun as a generic ELF program. V2 tried the JavaScript copy and `--smol` separately and together with Bun. Only the source rewrite won the array test. On the products API, `--smol` reduced both time and PSS in three of five rounds. Acceptance required four.

## Reproduction

We retained the [V1 measurement setup](api.md). We used Node.js 24.22.1, Bun 1.5.0, Go 1.27.1 and Tavu 2.0.0-dev on the same machine. Other jobs were running. We measured the V1 and V2 tables at different times. Assess the effect against the original in the same table.

```bash
export TAVU=./tavu
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0,1,2,6,7,8 --client 3,4,5,9,10,11
```

Adjust CPU numbers to match your physical cores. Both runtimes use the same `node:http` API. This measurement excludes Bun’s own `Bun.serve`.
