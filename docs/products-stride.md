# Generating rows for the requested category

The [products server](../example/products.cjs) creates 256 objects at startup. Product indices in category 3 increase by eight, starting at 3, 11, 19. On the first query the new candidate generates these 32 rows directly. It computes the sum and JSON string in the original order. Later queries can reuse the string. It does not keep the product array in memory permanently.

This method does not always offset the cost of generating new objects per request. In particular, responses exceeding 32,768 UTF-16 code units are never cached. Querying all eight categories may require generating rows once per category. The sample source file is 997 bytes, the previous cached copy 1,241 bytes and the new copy 1,410 bytes.

## Scope and tests

Tavu selects only code that meets the [fixed table rule](products.md) and computes the group column directly as the row number modulo a constant. The divisor must be between 1 and 64. A repeated group column, name collision or different expression may trigger the previous method. The request key must be a numeric integer. For example, `"0"`, `0n` and `0.5` yield empty results. `-0` and `0` belong to the same group.

The [output test](../tests/test_static_json.py) divided 257 rows across eight categories. Repeated requests for groups 0 and 7 generated 65 rows in total. Invalid keys, including objects that throw on coercion, generated no rows. Original and rewritten programs produced byte-identical output on Node.js and Bun.

In this example Tavu measures the copy generating the requested group as `source` and the copy retaining the full table as `source+full-table`. If runtime combinations are enabled, it also tries both with `--optimize-for-size` on Node.js and `--smol` on Bun. A `strategy` value of `stride` in the analysis JSON indicates this method applies. Measurements determine the final decision.

## Experimental setup

Two separate Namespace 8×16 machines used the [previous experiment’s](products-low.md) load order, processor allocation and durations. Each machine ran 48 trials with one second of warm-up and five seconds of measurement per run. The first experiment compared the original server with the new copy plus the low-memory setting. In the second experiment both copies used the same low-memory setting. The old cached copy was identical to the one in the previous experiment.

Percentages use each experiment’s own reference. Request throughput and server CPU time per request use totals. Peak PSS and p99 latency are medians over four runs. Four repetitions cannot establish that small differences persist.

## Comparison with the original command

We verified 18,136,695 responses on the [first machine](../benchmarks/products-stride-namespace.json). These differences include the combined effects of row generation, JSON caching and the runtime setting.

| Runtime | Concurrent requests | Requests/s | CPU/request | Peak PSS | p99 | Faster rounds |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +5.59% | −9.77% | −3.84% | −6.64% | 4/4 |
| Bun | 1 | +4.82% | −8.35% | +2.58% | −6.42% | 4/4 |
| Node.js | 16 | +53.26% | −36.77% | −2.46% | −19.98% | 4/4 |
| Bun | 16 | +15.31% | −16.60% | −4.62% | +5.05% | 4/4 |
| Node.js | 64 | +60.72% | −38.46% | −7.73% | −17.94% | 4/4 |
| Bun | 64 | +39.08% | −29.95% | −14.15% | −10.29% | 4/4 |

At 64 concurrent requests both runtimes sped up while CPU time, memory and p99 fell. At one concurrent request Bun peak PSS rose 2.58%. At 16 concurrent requests Bun p99 latency rose 5.05%. We failed to meet the initial goal of eliminating Bun’s low-load memory increase in this experiment.

## Comparison with the previous cache

We verified 20,889,730 responses on the [second machine](../benchmarks/products-stride-paired.json). Both sides of this comparison cache JSON results.

| Runtime | Concurrent requests | Requests/s | CPU/request | Peak PSS | p99 | Faster rounds |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +1.11% | −1.00% | +1.30% | −3.07% | 3/4 |
| Bun | 1 | −3.62% | +4.81% | +0.36% | +5.16% | 1/4 |
| Node.js | 16 | −1.20% | +1.69% | −2.54% | +1.21% | 1/4 |
| Bun | 16 | +1.94% | −1.80% | +0.62% | +0.49% | 2/4 |
| Node.js | 64 | +0.60% | −0.40% | +3.26% | −0.73% | 3/4 |
| Bun | 64 | −1.85% | +1.83% | −1.65% | +3.17% | 2/4 |

Although the new method retains fewer rows, it showed no consistent advantage in process-wide memory or speed. In particular, at one concurrent request Bun throughput fell 3.62% and CPU cost rose 4.81%. We cannot attribute the entire speed gain over the original command at high traffic to row generation.

## Automatic selection

On the [third machine](../benchmarks/products-stride-selection.json) each candidate ran five times with 16,000 requests. On Node.js with the low-memory setting the new copy saved 2.19% memory and the old copy 2.20%. Both fell short of the 3% threshold.

On Bun the new copy with `--smol` cut time by 16.98%, CPU cost by 9.64% and peak PSS by 6.81% in the first stage. Under sustained load memory rose 9.97% at one concurrent request. At 16 concurrent requests p95 met the criterion in only two paired runs. At 64 concurrent requests the memory gain was 0.25%. Only the top candidate underwent sustained load in this experiment. Tavu kept the original command on both runtimes.

## Reproduction

The first two commands read the archive offline. Each of the next three Namespace commands starts a separate paid machine.

```bash
./tavu latency-report benchmarks/products-stride-namespace.json
./tavu latency-report benchmarks/products-stride-paired.json --json
mkdir -p .work
scripts/namespace_gate.sh .work/new-original low
scripts/namespace_gate.sh .work/new-comparison stride
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/new-selection products
```
