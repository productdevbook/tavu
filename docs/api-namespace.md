# Tavu V2 verification on Namespace

[Raw measurements](../benchmarks/api-namespace.json) cover three separate experiments. The main load test verified 10,249,817 responses. The client recorded no errors. Each row shows totals over four runs, request throughput based on actual elapsed time, the median of four peak PSS values and peak RSS.

| Load | Runtime | Selected setting | Successful requests | Requests/s | PSS (MiB) | RSS (MiB) |
|---|---|---|---:|---:|---:|---:|
| Products | Node.js | Original | 1,111,811 | 55,585 | 70.99 | 73.43 |
| Products | Node.js + Tavu | Original | 1,127,966 | 56,394 | 72.09 | 74.63 |
| Products | Bun | Original | 2,530,710 | 126,531 | 65.72 | 66.85 |
| Products | Bun + Tavu | Original | 2,734,216 | 136,706 | 66.07 | 67.43 |
| Array | Node.js | Original | 17,065 | 850 | 195.21 | 197.43 |
| Array | Node.js + Tavu | Source and memory settings | 1,117,731 | 55,881 | 82.18 | 84.53 |
| Array | Bun | Original | 15,687 | 781 | 71.72 | 73.04 |
| Array | Bun + Tavu | Source and `--smol` | 1,594,631 | 79,729 | 61.80 | 64.09 |

Tavu selected the original command for both runtimes on the products API. Throughput differed by 8% between two groups running the same Bun command. That difference shows the test’s own variability. There is no proven gain on the products API.

Each array test request generates 1,200–1,270 elements. Using `push` in place of copying the whole array on every insertion greatly reduces the work. Round-by-round speed ratios ranged from 61.8–72.5 times on Node.js and 95.7–109.7 times on Bun. Do not interpret this synthetic example as a general API speedup.

## Count and content checks

A [separate audit](../scripts/audit_api.py) added request counters to temporary server copies. Each version ran for two seconds. Client success counts matched server request counts in each of eight runs, totaling 651,523 requests. Those runs were excluded from speed measurements. A Python client also checked status and response body on 88 requests including eight product categories and array sizes held out from measurement. Tests included invalid paths and out-of-range values. These checks do not guarantee equivalence for all possible inputs.

## Code rewrite alone

We remeasured the same code as in the previous local selection without additional runtime settings in 16 runs. The rewritten files matched the local experiment byte for byte. We verified 3,196,153 responses with no errors. Each version was compared with its original remeasured in this control group.

| Array test | Successful requests | Requests/s | PSS (MiB) | RSS (MiB) |
|---|---:|---:|---:|---:|
| Node.js | 16,993 | 846 | 195.98 | 197.84 |
| Node.js + source | 1,131,994 | 56,597 | 83.88 | 85.64 |
| Bun | 18,040 | 899 | 71.65 | 73.20 |
| Bun + source | 2,029,126 | 101,452 | 77.78 | 80.04 |

The rewrite alone increased Bun throughput by a factor of 112.9 and raised PSS 8.6%. In the main experiment the rewrite with `--smol` increased throughput by a factor of 102.1 and reduced PSS 13.8%. This reproduced the local finding of no Bun memory savings with code changes alone. The groups ran at different times, so we cannot attribute the entire difference to one setting.

## Experimental conditions

We used a temporary 8 vCPU, 16 GB AMD EPYC machine on Namespace with a Python 3.12.16 Bookworm container. After transfer we verified SHA-256 digests of the local Node.js 24.22.1, Bun 1.5.0, Tavu 2.0.0-dev and test files. We built the Go client locally. The server used virtual CPUs 0–3 and the client 4–7. Threads of the same core stayed together. Traffic stayed on the machine over HTTP/1.1. Concurrency was 16 with a one-second warm-up and five seconds per measurement. We repeated settings selection and measurement in the [local experiment](api-v2.md) order. Avoid direct comparisons with local PSS because the machine and other running processes differed.

You can repeat the experiment on Linux with the same CPU layout, the prebuilt Linux package, Node.js, Bun, Go, Python and taskset.

```bash
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0-3 --client 4-7
python3 scripts/audit_api.py "$out"
python3 scripts/bench_api.py "$out" --server 0-3 --client 4-7 --source-only
```

The last command requires selection of a source rewrite for both runtimes. It writes a separate `source.json` file.
