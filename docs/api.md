# HTTP API test with Node.js and Bun

The [raw results](../benchmarks/api.json) include request count, error count, duration and server memory for each round.

## Results

We verified 1,818,838 responses in 32 runs with no errors. Each row covers four runs. Memory is in MiB.

| Test | Runtime | Selection | Successful requests | Requests/s | RAM (PSS) | Peak RSS |
|---|---|---|---:|---:|---:|---:|
| Products | Node.js | Original | 312,948 | 15,640.1 | 28.91 | 74.63 |
| Products | Node.js + Tavu | combined | 310,454 | 15,519.3 | 28.19 | 73.05 |
| Products | Bun | Original | 443,066 | 22,150.0 | 67.38 | 71.07 |
| Products | Bun + Tavu | release | 442,269 | 22,111.6 | 66.98 | 70.37 |
| Array | Node.js | Original | 6,690 | 331.1 | 87.44 | 131.65 |
| Array | Node.js + Tavu | source | 293,096 | 14,652.0 | 34.75 | 79.44 |
| Array | Bun | Original | 5,121 | 252.8 | 70.93 | 73.36 |
| Array | Bun + Tavu | release | 5,194 | 256.1 | 70.41 | 73.7 |

Bun was fastest on the products API. The memory settings selected for Node.js produced no clear speed gain in the independent test. PSS fell 2.5%. Both Bun tests repeated the same command, so we cannot attribute the differences to Tavu.

In the synthetic Node.js test, Tavu replaced `records = [...records, i * 19 % 23]` with `records.push(i * 19 % 23)`. Request throughput rose by a factor of 44.3 and PSS fell 60.3%. The gain is specific to this copying pattern.

## Test scope

- The [products API](../example/products.cjs) selects 32 products in one of eight categories from 256 in-memory records, adds up prices and returns JSON. It uses no external database, disk access or TLS. To try it, run `node example/products.cjs` or `bun example/products.cjs` and open `http://127.0.0.1:3000/products/0`.
- The [synthetic array test](../example/server.cjs) copies the entire array on each insertion. The client requests eight sizes from 1,200 to 1,270. This example tests a specific Tavu rewrite.
- Both runtimes use the same CommonJS files and `node:http` interface. We did not measure Bun’s own `Bun.serve`. Tavu 1.0.0 can inspect Node.js source and V8 settings. It treats Bun as a generic ELF program. BOLT is off for both. `release` runs the original command unchanged.

## Measurement

We used Ubuntu 24.04 x86-64, Ryzen 5 3600, Node.js 24.22.1, Bun 1.5.0 and Go 1.27.1. Other jobs were running on the computer. Small differences may change on repeat runs.

1. [Settings selection](../scripts/tune_api.sh) runs separately for each API and runtime. Tavu measures five rounds with 16,000 requests for products and 400 for the array test. An extra check tests the same inputs in a different order with 37 requests. The performance table excludes selection and bundle verification time.
2. The [independent test](../scripts/bench_api.py) starts one server per run. Server and client use separate groups of physical cores. Over four rounds each version occupies each position once. Each run sends requests for five seconds after a one-second warm-up. Outstanding requests finish. Throughput is total successful requests divided by total actual measurement time.
3. The [Go client](../scripts/api_load.go) reuses connections over local HTTP/1.1 with up to 16 concurrent requests. Only HTTP 200 responses with a byte-for-byte match to the expected body count as successes.
4. The RAM column takes peak server PSS sampled roughly every 40 ms in each run and shows the median of four peaks. PSS counts the process’s share of shared pages. JSON also includes peak RSS recorded by Linux over the process lifetime. Client memory is excluded.

## Reproduction

From the repository root, [build the Linux package](../README.md) or put the prebuilt package at `dist/tavu-linux`. You need Go, Python 3, Node.js, Bun and taskset. Use a new output directory.

```bash
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0,1,2,6,7,8 --client 3,4,5,9,10,11
cat "$out/results.json"
```

Adjust CPU numbers to match `lscpu -e=CPU,CORE` on your machine. Keep threads of the same physical core in the same group.
