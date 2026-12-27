# Separate effects of source rewriting and memory settings

In the [previous products API experiment](products-stride.md) Bun used more memory at one concurrent request. This time we tried four commands on the same server. `latency-report` shows which two commands each comparison uses.

| Label | Source | Memory setting |
|---|---|---|
| Original | [Products API](../example/products.cjs) | Off |
| Setting | Original | On |
| Rewrite | Row generation for the requested category and bounded JSON cache | Off |
| Combined | Same rewritten copy | On |

We used `--optimize-for-size` for Node.js v24.22.1 and `--smol` for Bun 1.5.0. All four commands per runtime ran on the same Namespace 8×16 machine. We measured the two runtimes on separate machines. Each load level had four rounds. Each command ran once in each position. Each run used a fresh server with one second of warm-up and five seconds of load. The client checked HTTP status and body. The server used logical processors 0–3 and the client 4–7.

Requests per second and server CPU time per request use totals. Peak PSS and p99 latency are medians over four runs. At concurrency 1 the client sends another request as soon as a response arrives. This does not represent an idle server or one receiving infrequent requests.

## Memory measurement

We read the server’s `smaps_rollup` roughly every 40 ms. For each run we recorded anonymous, file-backed and shared memory separately from the sample with the highest PSS. We did not sum component peaks from different times. In `--json` output, `median_paired_delta_kib` gives the median of within-round differences between the two measurements for each component. The component medians may sum to a different value from the difference between peak PSS medians. `lower_pss_trials` counts rounds where the candidate used less peak PSS.

Four repetitions cannot establish that small differences persist. This experiment does not isolate the effects of caching and row generation within the rewrite.

## Node.js

For [13,197,678 verified responses](../benchmarks/products-matrix-node.json), percentages show the change from the left command to the right. The last column counts rounds where PSS fell.

| Concurrent requests | Comparison | Requests/s | CPU/request | Peak PSS | p99 | Lower PSS |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Original → Setting | +2.03% | −2.45% | +1.00% | −3.50% | 1/4 |
| 1 | Original → Rewrite | +9.07% | −11.59% | −0.79% | −5.59% | 2/4 |
| 1 | Original → Combined | +7.26% | −10.10% | −2.07% | −4.55% | 4/4 |
| 1 | Rewrite → Combined | −1.66% | +1.68% | −1.30% | +1.11% | 2/4 |
| 1 | Setting → Combined | +5.13% | −7.85% | −3.04% | −1.09% | 3/4 |
| 16 | Original → Setting | +0.13% | +0.32% | −2.75% | −3.78% | 4/4 |
| 16 | Original → Rewrite | +63.74% | −41.44% | +0.50% | −20.16% | 1/4 |
| 16 | Original → Combined | +50.01% | −35.33% | −2.19% | −18.84% | 4/4 |
| 16 | Rewrite → Combined | −8.38% | +10.42% | −2.68% | +1.65% | 4/4 |
| 16 | Setting → Combined | +49.81% | −35.54% | +0.57% | −15.65% | 2/4 |
| 64 | Original → Setting | −0.72% | +0.52% | −8.53% | +1.32% | 4/4 |
| 64 | Original → Rewrite | +80.58% | −45.06% | +2.36% | −26.13% | 0/4 |
| 64 | Original → Combined | +69.07% | −41.55% | −6.48% | −28.20% | 3/4 |
| 64 | Rewrite → Combined | −6.38% | +6.38% | −8.64% | −2.80% | 4/4 |
| 64 | Setting → Combined | +70.29% | −41.85% | +2.24% | −29.13% | 1/4 |

At 64 concurrent requests the rewrite alone raised throughput 80.58% and peak PSS 2.36%. Adding the size setting to the rewritten copy reduced throughput 6.38% and peak PSS 8.64%. The combined command improved all four metrics over the original. At 1 and 16 concurrent requests the combined command’s memory gain stayed below 3%.

## Bun

For [20,858,160 verified responses](../benchmarks/products-matrix-bun.json), percentages show the change from the left command to the right. The last column counts rounds where PSS fell.

| Concurrent requests | Comparison | Requests/s | CPU/request | Peak PSS | p99 | Lower PSS |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Original → Setting | −0.85% | +0.86% | −2.66% | +4.05% | 4/4 |
| 1 | Original → Rewrite | +5.60% | −9.87% | −2.84% | −9.12% | 4/4 |
| 1 | Original → Combined | +3.77% | −10.94% | −0.26% | −3.72% | 3/4 |
| 1 | Rewrite → Combined | −1.74% | −1.19% | +2.65% | +5.95% | 0/4 |
| 1 | Setting → Combined | +4.66% | −11.69% | +2.46% | −7.47% | 0/4 |
| 16 | Original → Setting | −8.95% | +12.88% | −6.12% | +17.28% | 4/4 |
| 16 | Original → Rewrite | +9.66% | −13.57% | −0.58% | +7.63% | 3/4 |
| 16 | Original → Combined | +13.08% | −14.65% | −6.09% | +3.78% | 4/4 |
| 16 | Rewrite → Combined | +3.12% | −1.25% | −5.54% | −3.58% | 4/4 |
| 16 | Setting → Combined | +24.20% | −24.38% | +0.03% | −11.52% | 2/4 |
| 64 | Original → Setting | −10.90% | +14.46% | −15.02% | +22.86% | 4/4 |
| 64 | Original → Rewrite | +15.31% | −16.77% | −9.41% | +5.40% | 4/4 |
| 64 | Original → Combined | +20.17% | −19.77% | −13.70% | +8.57% | 4/4 |
| 64 | Rewrite → Combined | +4.22% | −3.61% | −4.73% | +3.01% | 4/4 |
| 64 | Setting → Combined | +34.86% | −29.91% | +1.55% | −11.63% | 1/4 |

At one concurrent request the source rewrite alone used less peak PSS than the original in all four rounds. Adding `--smol` to that rewritten script lowered peak PSS in none of the four rounds. Median peak PSS rose 2.65%. Median per-round differences were +1,868 KiB for anonymous memory, +157 KiB for file-backed memory and zero for shared memory. The 0.26% drop from the original to the combined command shows the increase in previous runs did not recur this time.

At 16 and 64 concurrent requests adding the same flag to the rewritten script reduced peak memory in all four rounds. However, the combined command raised p99 latency by 3.78% and 8.57% respectively over the original. Tavu therefore continues measuring both candidates. This report does not change automatic selection thresholds.

## Tavu candidate preparation cost

Tavu parses the input in a single JavaScript process and generates two copies, avoiding examination of the same input in two separate processes. Each copy undergoes a separate syntax check. The first candidate remains usable if writing the second copy fails. Existing files are never overwritten.

In the [local measurement](../benchmarks/rewrite-pair.json) execution order alternated for ten pairs after one warm-up pair. On every repetition we compared both files produced by both runtimes byte for byte with the previous version.

| Runtime | Preparation time, ms | Child process CPU time, ms |
|---|---:|---:|
| Node.js | 244.00 → 130.23 | 159.83 → 84.18 |
| Bun | 132.84 → 99.58 | 96.46 → 57.94 |

The table shows medians. This measurement includes starting JavaScript processes, inspecting input, preparing and checking outputs and writing them. It excludes Tavu’s performance tests for all candidates. Other jobs were running on the local machine.

## Reproduction

The first two commands read the archives. The third compares local copy generation. By default both separate invocations use the same current script. The recorded measurement supplied the script from version `84ee591` via `--previous` for the two invocations. The last two commands create separate paid Namespace machines.

```bash
./tavu latency-report benchmarks/products-matrix-node.json
./tavu latency-report benchmarks/products-matrix-bun.json --json
python3 scripts/bench_rewrite_pair.py
mkdir -p .work
scripts/namespace_gate.sh .work/new-node matrix-node
scripts/namespace_gate.sh .work/new-bun matrix-bun
```
