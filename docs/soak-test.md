# Five-hour local API experiment

The [raw log](../benchmarks/soak-5h.jsonl) records 204,218,371 correct responses in 181 runs with zero request errors. Each block contains nine commands. Only one command fit in the remaining time for the last block. We excluded that block’s 4,228,467 responses from comparison, leaving **199,989,904 responses** in 20 complete blocks.

Measurements ran from December 26, 2026 at 23:53 to December 27 at 04:51 Berlin time. Each run started a new server. Consequently the results do not show how much memory a single process retained over five hours. The longest single load lasted 180 seconds.

## Six complete 180-second blocks

| Workload | Command | Requests/s | CPU µs/request | Peak PSS (MiB) |
|---|---|---:|---:|---:|
| Array | Node.js | 357 | 2,469.94 | 97.67 |
| Array | Node.js + push | 13,305 | 47.69 | 47.95 |
| Array | Bun | 334 | 2,790.40 | 75.78 |
| Array | Bun + push | 15,306 | 40.22 | 63.72 |
| Array | Bun + push + --smol | 14,332 | 42.84 | 53.90 |
| Products | Node.js | 11,223 | 50.31 | 33.26 |
| Products | Node.js + --optimize-for-size | 13,855 | 46.86 | 27.41 |
| Products | Bun | 16,913 | 34.88 | 55.21 |
| Products | Bun + --smol | 15,526 | 36.32 | 53.44 |

In the array workload replacing the loop that copied the entire array at each insertion with `push` improved speed and peak memory on both runtimes. In the products workload Bun’s `--smol` lowered both memory and throughput. These direct comparisons apply to this experiment. Alone they provide neither a memory leak diagnosis nor an automatic selection decision.

## Method and limits

We used the [server](../example/server.cjs), [products API](../example/products.cjs) and [experiment script](../scripts/soak_api.py) pinned at the start. The path checks and product cache later added to the current server were absent. The client checked HTTP 200 and expected bodies with 16 concurrent requests. Figures exclude two seconds of warm-up. Client and server shared the same two logical processors.

Command order changed each block. There are seven complete blocks each for 30 and 90 seconds and six for 180 seconds. Throughput is total correct responses divided by total time. CPU cost is server CPU time divided by correct responses. We sampled PSS roughly every 250 ms. The table shows medians of sampled peaks per run. The log contains the peak and a downsampled history. Shared pages and other local jobs may affect results.

```bash
./tavu soak-report benchmarks/soak-5h.jsonl
./tavu soak-report benchmarks/soak-5h.jsonl --json
```
