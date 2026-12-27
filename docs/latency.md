# Concurrency and latency on the products API

We ran 48 trials of the [products API](../example/products.cjs) on a Namespace 8x16 machine. All 12,653,355 responses matched HTTP 200 and the expected body. The [raw results](../benchmarks/latency-namespace.json) include duration, response count, latency distribution and server memory for each run.

At 64 concurrent requests Bun’s `--smol` reduced median peak PSS by 9.4%. Throughput fell 3.6% and p99 latency rose 5.5%. Node.js’s `--optimize-for-size` reduced PSS by 8.1% under the same load. Throughput fell 6.5% and p99 rose 6.3%. Neither setting improved speed and RAM together under heavy load.

| Concurrent requests | Command | Requests/s | p95 (µs) | p99 (µs) | PSS (MiB) |
|---:|---|---:|---:|---:|---:|
| 1 | `node` | 8,820 | 143.0 | 200.0 | 72.70 |
| 1 | `node --optimize-for-size` | 9,005 | 137.5 | 194.5 | 71.41 |
| 1 | `bun` | 10,140 | 121.5 | 160.0 | 59.88 |
| 1 | `bun --smol` | 9,824 | 128.5 | 175.5 | 58.78 |
| 16 | `node` | 47,904 | 713.0 | 1,014.0 | 72.47 |
| 16 | `node --optimize-for-size` | 46,331 | 732.0 | 1,035.0 | 69.89 |
| 16 | `bun` | 94,342 | 480.5 | 754.5 | 65.63 |
| 16 | `bun --smol` | 90,148 | 562.5 | 820.5 | 62.51 |
| 64 | `node` | 53,081 | 2,315.0 | 3,030.0 | 75.15 |
| 64 | `node --optimize-for-size` | 49,647 | 2,510.0 | 3,220.0 | 69.04 |
| 64 | `bun` | 108,630 | 1,395.0 | 1,985.0 | 75.74 |
| 64 | `bun --smol` | 104,707 | 1,445.0 | 2,095.0 | 68.65 |

## Method

Node.js 24.22.1 and Bun 1.5.0 ran the same `node:http` file. The server used virtual CPUs 0–3 and the client 4–7. Each setting and concurrency level used a new server in each of four rounds. Order changed every round. A one-second warm-up preceded five seconds of local HTTP/1.1 requests. Timing includes completion of final requests. Each worker starts another request after verifying the response. We did not measure external network or database latency.

Requests per second in the table equal total successful requests divided by total time. The p95 and p99 columns show medians of individual run percentiles. PSS is the median of sampled peaks from four servers. Small differences may vary on repetition. This comparison measures runtime settings directly. Results do not imply Tavu selected those settings.

```bash
scripts/namespace_gate.sh .work/new-latency latency
```

The command starts a temporary paid machine and downloads results to `reports.tgz` in the output directory. Choose a new directory name for other experiments.
