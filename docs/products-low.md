# Low-memory settings and a fixed JSON cache for the products API

In the [previous local experiment](idle-memory.md) Node.js throughput increased while memory at the end of the idle period fell. This time we used Node.js v24.22.1 and Bun 1.5.0 on two separate Namespace 8×16 machines for the same [products API](../example/products.cjs). We added `--optimize-for-size` on Node.js and `--smol` on Bun to Tavu’s rewritten copy. Original command settings stayed unchanged.

## Automatic selection

[Tavu 2.0.0-dev.20 measurements](../benchmarks/products-low-selection.json) include five runs of 16,000 requests each per candidate and response checks on different inputs. Tavu kept the original command on both runtimes.

- On Node.js the combined candidate cut median time by 24.10% and CPU time by 21.09%. Peak PSS fell from 73,231 KiB to 71,037 KiB, a 2.996% gain. Both time and memory fell in four of five paired runs. The decision used unrounded values, so the 3% memory requirement was unmet.
- On Bun the first stage cut time by 9.09%, CPU time by 4.71% and PSS by 5.93%. However, under sustained load lasting three seconds each, memory rose 6.21% at one concurrent request. At 16 concurrent requests p95 latency rose 2.81%. At 64 concurrent requests memory fell only 1.47%.

I changed the local launch script during the experiment, so after downloading the reports the shell reread the end of the file and reported an error. Both bundles passed verification on the remote machine. We read both JSON records from the downloaded archive and reverified selections from raw data.

## Direct comparison at three load levels

In the [raw measurements](../benchmarks/products-low-namespace.json) each command ran four times per load level. Each run used a fresh server, one second of warm-up and five seconds of measurement. Command order changed between rounds. The server used logical processors 0–3 and the client 4–7. We checked responses from the original script and rewritten copy against expected HTTP status and body.

Throughput is total successful requests divided by total time. CPU cost is the total increase in server process user and kernel CPU times divided by verified requests. It excludes client CPU time. We sampled peak PSS roughly every 40 ms. The memory and p99 columns compare medians over four runs.

We verified 15,625,994 responses in 48 runs. Percentages show changes relative to the original command on the same runtime. The last column counts rounds out of four where the candidate handled more requests.

| Runtime | Concurrent requests | Requests/s | CPU/request | Peak PSS | p99 | Faster rounds |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +4.89% | −7.65% | −4.19% | −4.63% | 4/4 |
| Bun | 1 | +4.70% | −7.87% | +1.98% | −6.12% | 4/4 |
| Node.js | 16 | +53.26% | −36.95% | −1.03% | −16.73% | 4/4 |
| Bun | 16 | +8.91% | −10.28% | −5.88% | −1.69% | 3/4 |
| Node.js | 64 | +58.65% | −37.85% | −4.56% | −15.50% | 4/4 |
| Bun | 64 | +19.84% | −17.63% | −6.38% | −2.16% | 3/4 |

Node.js speed and CPU gains grew under heavy load. At 16 concurrent requests the memory gain stayed below 3%. Both experiments showed increased Bun memory at low load. We evaluated the results separately because load durations and measurement methods differed across machines. Results for this API with repeated requests for the same categories cannot be generalized to services with variable content.

## Reproduction

The first command reads the archive offline. The next two experiments start separate paid Namespace machines. The selection experiment uses the local Linux package. The recorded selection report used dev.20.

```bash
./tavu latency-report benchmarks/products-low-namespace.json
mkdir -p .work
scripts/namespace_gate.sh .work/new-low low
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/new-selection products
```
