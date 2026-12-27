# Memory retained by the server after requests

In the [five-hour experiment](soak-test.md) each run started a new server. Here the same process handles four bursts of load with five idle seconds between rounds. The aim is to distinguish peak memory during operation, memory after the last response and memory retained when no requests arrive.

We compared the [products server](../example/products.cjs) with a copy using Tavu’s [fixed table rewrite](products.md). We checked that both runtimes produced identical JavaScript copies. The initial experiments used no additional runtime flags. This direct experiment makes no automatic selection.

## Method

- Node.js and Bun ran in parallel on separate processor sets. Each runtime launched servers in the order original, rewritten, rewritten, original. We paired the first two launches and the last two launches separately. Each pair compared rounds with matching indices.
- Each server handled eight boundary checks and 2,048 warm-up requests. The same process then completed four rounds of 80,000 requests each with 16 concurrent clients. We compared return codes and response bodies with expectations.
- No requests went out for five seconds after each load. We read server PSS roughly every 20 ms under load and once per second while idle. We did not force garbage collection.
- Throughput equals verified requests divided by total active time, including launching the client and detecting its completion. CPU covers only server CPU time under active load. Memory values are medians over eight rounds. Drop is the median of per-round differences between PSS at the end of load and the end of idle time.
- Shared pages and other jobs on the machine can affect PSS and time. The four rounds in one process are dependent. This short experiment cannot diagnose a memory leak.

## Results with separate runtime copies

The [Node.js](../benchmarks/idle-node.json) and [Bun](../benchmarks/idle-bun.json) experiments verified HTTP status and response body for 640,000 measured requests per version, 2,560,000 in total. This excludes warm-up and boundary checks. Node.js v24.22.1 used logical processors 0, 1, 6, 7 and Bun 1.5.0 used 2, 3, 8, 9.

| Runtime | Script | Requests/s | CPU µs/request | Peak PSS (MiB) | End of load (MiB) | Five seconds later (MiB) |
|---|---|---:|---:|---:|---:|---:|
| Node.js | Original | 12,559.25 | 54.17 | 70.59 | 70.58 | 70.59 |
| Node.js | Rewritten | 16,979.24 | 45.11 | 71.04 | 71.04 | 71.03 |
| Bun | Original | 14,967.95 | 41.53 | 47.12 | 47.12 | 42.27 |
| Bun | Rewritten | 18,210.56 | 37.34 | 49.11 | 47.49 | 43.00 |

The rewrite increased requests per second by 35.2% on Node.js and 21.7% on Bun. CPU time per request fell 16.7% and 10.1% respectively. After five seconds median PSS was 0.44 MiB higher on Node.js and 0.73 MiB higher on Bun. This experiment did not confirm idle RAM savings.

On Node.js the candidate had lower end-of-idle PSS in none of the eight paired runs. On Bun it was lower in three. In two Bun pairs time and peak PSS also fell without increasing CPU time.

## Effect of memory sharing

The first experiment used [installed Node.js](../benchmarks/idle-node-shared.json) and [installed Bun](../benchmarks/idle-bun-shared.json). Other tests accessed the same runtimes during measurement. In particular, the last two samples in one Bun idle period were 26.5 and 39.9 MiB. Since PSS divides shared page costs across processes, we cannot attribute this whole difference to the application.

For the second experiment we copied both runtimes into separate files used only for the experiment. The script removes these copies at the end. Shared operating system libraries and other jobs on the machine can still affect results. We did not combine absolute memory values from the two experiments.

## Rewrite with a low-memory setting

Using the same method and separate runtime copies we verified another 2,560,000 measured requests. Original script settings stayed unchanged. We added `--optimize-for-size` on [Node.js](../benchmarks/idle-node-low.json) and `--smol` on [Bun](../benchmarks/idle-bun-low.json) to the rewritten copy. SHA-256 digests of the server scripts and load tool matched the previous experiment.

| Runtime | Script and setting | Requests/s | CPU µs/request | Peak PSS (MiB) | End of load (MiB) | Five seconds later (MiB) |
|---|---|---:|---:|---:|---:|---:|
| Node.js | Original | 10,953.99 | 55.88 | 68.70 | 68.47 | 68.47 |
| Node.js | Rewrite and `--optimize-for-size` | 14,585.13 | 50.94 | 66.72 | 66.42 | 66.42 |
| Bun | Original | 12,197.38 | 42.36 | 47.86 | 47.21 | 40.81 |
| Bun | Rewrite and `--smol` | 17,519.71 | 37.50 | 47.10 | 46.30 | 42.23 |

On Node.js requests per second rose 33.1%. CPU time per request fell 8.8%, median peak PSS fell 2.9% and end-of-idle PSS fell 3.0%. End-of-idle PSS fell in all eight paired runs. In six, all four metrics improved together or CPU stayed unchanged while the others improved. In the two candidate processes memory rose by 3.20 and 3.21 MiB from the first idle period to the last. Whether the difference persists over longer periods remains open.

On Bun requests per second rose 43.6%. CPU time per request fell 11.5% and median peak PSS fell 1.6%. End-of-idle PSS rose 3.5%. The candidate used less memory at the end of idle time in none of the eight paired runs.

Percentages use each runtime’s original script in this experiment. Other tests ran on the same machine, so we cannot attribute differences between experiments solely to the flag. Tavu also tests `source+v8-small` for the `static-table-json` rewrite. `--no-combine` disables that trial. This table does not determine automatic selection.

## Reading the report

`idle-report` calculates the difference between the first and last idle values in the same process separately for each server. In `--json` output, `idle_shift_mib` gives those two differences and `idle_curve_mib` gives median PSS at each idle second. A negative drop means memory increased.

`joint_wins` counts only paired runs where candidate time, peak PSS and end-of-idle PSS fell without increasing CPU time. The counter applies no decision threshold.

## Reproduction

```bash
./tavu idle-report benchmarks/idle-node.json
./tavu idle-report benchmarks/idle-bun.json --json
NODE_CPUS=0,1,6,7 BUN_CPUS=2,3,8,9 scripts/bench_idle.sh new-trial
```

The first two commands read archived measurements offline. The last starts a fresh experiment with Go, Node.js, Bun, Python and Linux taskset. Adjust processor lists for your machine. For a shorter functional check append `--count 128 --cycles 2 --idle 1` to the last command. Timings from this check are unsuitable for performance comparisons.


Use these commands to try low-memory settings and read archived results.

```bash
scripts/bench_idle.sh new-trial-low --low-memory
./tavu idle-report benchmarks/idle-node-low.json
./tavu idle-report benchmarks/idle-bun-low.json
```
