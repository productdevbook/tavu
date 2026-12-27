# Generating JSON from a fixed products table

The [products API](../example/products.cjs) divides 256 products into eight categories. Everyone requesting the same category receives the same response. On the first query Tavu filters, sums and generates JSON in the original order. On subsequent queries for the same key it reuses only the JSON string.

## Direct measurement

We ran 48 trials on a Namespace 8x16 machine with Node.js v24.22.1 and Bun 1.5.0. We verified HTTP 200 and the expected body for 17,823,213 requests. Each cell shows original command → rewritten copy. Both runtimes used the same copy without additional runtime flags.

| Runtime | Concurrent requests | Total responses | Requests/s | Peak PSS (MiB) | p99 (µs) |
|---|---:|---:|---:|---:|---:|
| Node.js | 1 | 200,587 → 212,748 | 10,029 → 10,637 | 72.75 → 72.96 | 156 → 155 |
| Bun | 1 | 226,657 → 221,790 | 11,333 → 11,089 | 60.11 → 58.68 | 135 → 134 |
| Node.js | 16 | 1,043,450 → 1,686,477 | 52,168 → 84,320 | 72.55 → 72.36 | 958.5 → 735.5 |
| Bun | 16 | 2,396,286 → 2,760,635 | 119,808 → 138,028 | 65.84 → 65.28 | 652 → 625.5 |
| Node.js | 64 | 1,128,385 → 1,981,446 | 56,405 → 99,053 | 74.58 → 72.61 | 2,710 → 1,990 |
| Bun | 64 | 2,610,664 → 3,354,088 | 130,519 → 167,688 | 78.19 → 75.37 | 1,665 → 1,455 |

At 64 concurrent requests both runtimes sped up in all four rounds. At one concurrent request Bun’s overall throughput fell 2.15% and Node.js PSS rose 0.29%. Small differences may vary between measurements. This experiment did not measure CPU time directly.

A fresh server warmed up for one second per run. Outstanding requests finished after five seconds of load. The server used processors 0–3 and the client 4–7. Command order rotated. Throughput is total correct responses divided by total measurement time. Memory is median peak server PSS sampled roughly every 40 ms. p99 is the median of the individual runs’ 99th percentiles.

A local script change during the experiment interrupted the archive download. We recovered [48 raw records](../benchmarks/products-namespace.json) from the client’s complete run log. We recalculated the summary and compared SHA-256 digests of the runtimes and rewritten file with the uploaded package.

## Automatic selection

In a [separate selection experiment](../benchmarks/products-selection.json) each command ran five times with 16,000 requests. Extra verification covered a different starting position and invalid requests. On Node.js the rewrite alone cut time by 24.0% and CPU time by 19.6%. PSS fell only 0.12%. On Bun time fell 12.9% and CPU time fell 12.5%, while PSS rose 2.1%.

On Bun the rewrite plus `--smol` passed initial screening. Under three seconds of sustained load, PSS rose 3.0% at one concurrent request. At 16 concurrent requests p95 rose 1.5%. Tavu requires at least 3% gains in both time and PSS plus CPU and latency checks at every load, so it kept the original command on both runtimes.

## Rule limits

`static-table-json` covers only recognized numeric tables built with `Array.from`, a strict equality filter, a sum and JSON output of those two fields. Tables can have up to 4,096 rows and 16 fields. The in-process cache holds up to 64 nonempty results. Each string is limited to 32,768 UTF-16 code units. This does not limit total process memory.

Changing products, personalized content and external data sources are outside this example’s scope. The rule relies on standard JavaScript built-in behavior. Equivalence cannot be guaranteed for code that modifies built-ins at runtime. Use `--no-source` to disable source rewrites.

## Verification

The first command checks the local report. The two Namespace commands start separate paid machines and require fresh output directories.

```bash
python3 scripts/check_latency.py benchmarks/products-namespace.json
mkdir -p .work
scripts/namespace_gate.sh .work/new-source source
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/new-products products
```
