# Tavu 2 development log

## 2.0.0-dev.1 · Confirming selection under sustained load

In the previous API experiment a candidate that used less memory for a fixed number of requests used more under sustained load. The new second stage compares only the candidate that passed initial selection with the original command again.

```bash
out=$(mktemp -d)
TAVU=./tavu TAVU_SUSTAIN_SECONDS=10 scripts/tune_api.sh "$out"
```

On your server add `--sustain-seconds 10` to `optimize --probe`. The optional `--sustain-cases` file contains one argument array per load, for example `[["-route","batch"]]`. Without a file Tavu uses one load without arguments. Tavu appends `-duration 10s` to those arguments. Output verification for the initial fixed workload remains unchanged. In timed mode the client must verify every response, print only one JSON object in the form `{"ok":1234,"errors":0,"seconds":10.002}` and leave standard error empty.

- For each input the original command and candidate run `--runs` times in alternating order. Median time per request and median peak PSS must drop at least 3%. Server CPU cost per request must not rise. Time and PSS must fall together in at least two thirds of paired runs.
- Server CPU time and peak PSS include startup. The client’s reported duration is checked against externally observed time. We assume the client correctly implements response verification.
- If the client reports an error, measurements are inconsistent or thresholds are missed, Tavu keeps the original command. The second stage tries no other candidates. Without this check the first-stage decision stands.
- The `sustained` field in `report.json` records separate measurements. `verify` recalculates the decision. The HTML report shows fixed-work and fixed-duration experiments separately.

## Soak test

`scripts/soak_api.py` expects the `load` client, `products.cjs`, `server.cjs` and Tavu-generated `optimized.cjs` in the input directory. `--until` sets the end limit in Unix time. It cycles through nine commands under 30, 90 and 180 seconds of load, recording each run in `trials.jsonl`. Warm-up takes 2 seconds. Server CPU timing starts after warm-up. PSS is sampled roughly every 250 ms with one sample in 20 saved for the curve. Avoid direct comparisons with [Namespace results](api-namespace.md) taken under different CPU limits.

## 2.0.0-dev.2 · Soak test report

`./tavu soak-report DIRECTORY/trials.jsonl` summarizes complete blocks by duration and command. `--json` provides machine-readable output. A block missing any of nine runs is excluded from metric calculations. A duplicate command within a block, failed request, invalid duration or inconsistent memory value stops the report. The error includes the line number.

Throughput equals total successes divided by total duration. CPU cost is in microseconds per request. Separate medians summarize peak PSS and the difference between final PSS and the first PSS after warm-up. A positive difference alone does not prove a memory leak.

## 2.0.0-dev.3 · Backup candidates under sustained load

`--sustain-seconds 5 --sustain-limit 2` tries up to two candidates in score order that passed first-stage thresholds on every input. The default limit is one. Testing stops at the first success. If the original command fails the load test there is no basis for comparison and no other candidate runs. Tavu remeasures the original command for each candidate. First-stage rejections stay excluded.

In `report.json` the last attempt appears in `sustained` and earlier attempts under `sustain_policy.prior`. `verify` checks the initial ranking, attempt order and stopping conditions. It also reads older single-stage and single-candidate bundles.

### Reproduction on Namespace

```bash
TAVU_PREPARE_ONLY=1 scripts/namespace_gate.sh .work/file-check
scripts/namespace_gate.sh .work/remote-trial
```

Give each command a fresh output directory. The first only prepares locally. The second starts a paid Namespace 8x16 machine. The time limit is nine minutes. The script shuts down its own machine on completion. You need authenticated `nsc`, Go, Node.js for Linux x86-64, Bun and the current `dist/tavu-linux` package. The script transfers only the test server, programs, test client, load settings, file digests and command script. Reports download to `reports.tgz` in the output directory.

### Array copying experiment

In the [raw Namespace data](../benchmarks/sustained-namespace.json) each runtime’s first candidate passed speed and memory criteria together in all five paired runs. The fixed workload was 300 requests, the separate check 37 requests and the second stage five runs of five seconds per version. The candidate limit was two. The first passed, so no backup was needed.

| Runtime | Setting | Median requests/s | Median peak PSS (MiB) | CPU (µs/request) |
|---|---|---:|---:|---:|
| Node.js | Original | 858.6 | 128.05 | 1,206.30 |
| Node.js | Source and trim | 39,105.4 | 75.83 | 26.39 |
| Bun | Original | 488.5 | 68.94 | 3,628.59 |
| Bun | Source and --smol | 45,639.9 | 63.68 | 32.50 |

This measurement ran the same synthetic array copying example with Node.js 24.22.1 and Bun 1.5.0. Each run starts a fresh server and the client begins 200 ms later. Server CPU cost includes startup. The previous independent load test used a separate warm-up run and different processor allocation. Do not derive speed ratios across experiments.

## 2.0.0-dev.4 · Slow HTTP responses

After preparing the client and result bundles with `scripts/tune_api.sh`, measure latency with `python3 scripts/bench_api.py DIRECTORY --latency`. Previously created experiment directories require a Go client update for this option. Use a fresh experiment directory to preserve an existing `results.json`.

Successful request timing starts immediately before the HTTP request and ends after body verification. Results include p50, p95, p99 and the slowest response in microseconds. For example, p95 is an upper time bound covering at least 95% of successful requests. The client rounds up to microseconds within the first millisecond. For longer durations bucket width is at most 1%. Each worker keeps its own fixed-size counter. Run summaries give median percentiles. Do not read these as percentiles over all pooled requests.

The local functional check measured 145,020 successful responses across both runtimes. It shared a machine with other experiments, so we excluded it from speed comparisons.

## 2.0.0-dev.4 · PSS variability and slope in soak tests

For repeated runs of the same duration and command in complete blocks, `soak-report` now shows median absolute deviation (MAD) separately for peak PSS and within-process PSS change. With at least two distinct start times it fits a linear slope to final PSS values and reports MiB/h. A single run or runs with identical timestamps yield no slope. JSON output uses `null`.

Calculations exclude incomplete blocks. Each soak run starts a fresh server, so a positive slope across runs alone does not prove a within-process memory leak. It could also reflect changing system conditions or experiment order. Consider PSS change for within-process growth, MAD for repeatability and slope for direction across runs together.

## 2.0.0-dev.5 · API path boundaries

The array API accepts only positive decimal integers as path components. Both `/0x10`, previously interpreted as 16 by JavaScript `Number()`, and `/01` with its leading zero now return 400.

On Node.js we separately tested the original server and the server with the safe source rewrite using a valid `/1` response, lower and upper boundaries, fractions, signed numbers, leading zeros, hexadecimal numbers and malformed paths. We also checked strict path matching, query suffixes and the POST error response on the products API. These correctness regression tests do not count toward performance selection. Selection thresholds stayed unchanged.

## 2.0.0-dev.6 · HTTP contract and concurrency

In `-n 37 -boundaries` mode the compiled Go client first sends eight requests to the products API or eleven to the array API separately from the load. It checks the expected status and body for the HTTP method and path. Incorrect or longer-than-expected content stops the test. The 37 normal requests count separately. Only inputs reserved for verification use these extra checks. They leave the measured fixed workload and timed tests unchanged.

`scripts/bench_api.py --concurrency` and the Go client’s `-concurrency` accept 1–256 simultaneous requests. The default is 16. `scripts/namespace_gate.sh .work/new-latency latency` measures the products API with 1, 16 and 64 concurrent requests four times per setting. Node.js and Bun run with original settings and separate memory options. The client records p50, p95, p99 and maximum latency in microseconds. This starts a time-limited Namespace machine.

## 2.0.0-dev.7 · Removing intermediate copies in Python range sums

In a function consisting of a single return statement, Tavu generates a `sum(range(...))` candidate for `sum(list(range(...)))` and `sum(tuple(range(...)))`. Numbers are summed in the same order. The rule covers one, two or three simple range arguments. Binding built-in names in the code skips the corresponding rewrite. Equivalent behavior is not guaranteed for dynamically modified built-ins or out-of-memory exceptions.

The [local measurement](../benchmarks/range-sum-python.json) includes five runs and two separate verification inputs. When the [sample function](../example/range_sum.py) summed a million integers in ascending order, median time fell from 99.3 to 42.4 ms and median peak RSS from 48.4 to 10.1 MiB. The second input contained 1.5 million integers starting at 3,000,000 and decreasing by two. Median time fell from 109.7 to 57.2 ms and median peak RSS from 67.6 to 10.1 MiB. We pinned the experiment to two logical processors on a machine running other jobs. Results are specific to this example.

```bash
out=$(mktemp -d)
echo '[["0","1000000","1"],["3000000","0","-2"]]' > "$out/cases.json"
echo '[["3","3","1"],["-7","20","3"]]' > "$out/check.json"
taskset -c 2,3 ./tavu optimize --runs 5 --cases "$out/cases.json" --verify-cases "$out/check.json" -o "$out/result" -- python3 example/range_sum.py
./tavu verify "$out/result"
```

## 2.0.0-dev.8 · Protecting slow responses during selection

`--sustain-seconds 5 --sustain-latency` also passes `-latency` to the client. The `latency_us` object in client JSON must give p50, p95, p99 and max as positive integers in nondecreasing order. Times are in microseconds. Even if speed, CPU and PSS pass, higher median p95 or p99 than the original on any input disqualifies a candidate. Invalid data prevents optimization. Measurement noise can affect selection for small differences. The default client protocol is unchanged.

```bash
TAVU=./tavu TAVU_SUSTAIN_SECONDS=5 TAVU_SUSTAIN_LATENCY=1 scripts/tune_api.sh "$(mktemp -d)"
```

The [Namespace latency experiment](latency.md) shows how different settings vary with load. It ran settings directly. Automatic selection is a separate operation.

## 2.0.0-dev.9 · Reusing JSON responses for fixed tables

The `static-table-json` rule uses a bounded cache to reduce repeated filtering and JSON generation. Both runtimes sped up under heavy load in the [products API experiment](products.md). Automatic selection could not confirm sufficient memory gains across all loads. `scripts/check_latency.py` checks raw measurements from this and the previous latency experiment.

## 2.0.0-dev.10 · File size in compiled programs

`compact` checks ELF headers and segments of the distribution copy. In the [comparison](compact.md) the Node.js file shrank 14.325%. Performance selection criteria stayed unchanged.

## 2.0.0-dev.11 · Measuring RAM and CPU in Go programs

ELF section names identify the Go runtime. Tavu automatically compares `GOMAXPROCS` and `GOGC` candidates. [Go tool experiments](go.md) cover two different programs producing text output and object files.

## 2.0.0-dev.12 · Remeasuring the selected candidate

With `--confirm-runs` ordinary commands and file-producing jobs can undergo [confirmation runs](confirmation.md). The [Go experiment](go.md) combined parallelism limits with a garbage collection setting. We fixed the HTML selection explanation showing the p99 field in place of the candidate name.

## 2.0.0-dev.13 · Removing intermediate lists in range comprehensions

In a single return statement `sum([expression for i in range(...)])` becomes a `sum(expression for i in range(...))` candidate for one synchronous, unfiltered generator with one to three `range` arguments. Expressions may contain only integer constants, the counter and integer operations. Binding `sum` or `range` disables rewriting. Elements are generated and summed in the same order. Equivalence excludes out-of-memory behavior from list construction.

In a [seven-run local measurement](../benchmarks/range-comprehension-python.json) with an ascending range of a million elements, median time fell from 195.0 to 155.9 ms and peak RSS from 44.1 to 5.9 MiB. With a descending range of one and a half million elements time fell from 254.7 to 203.4 ms and peak RSS from 63.2 to 5.9 MiB. The source candidate met speed and memory criteria together in 7/7 paired runs on both inputs. Outputs also matched for two small verification inputs. Results are specific to this machine and example.

## 2.0.0-dev.14 · Shrinking the Go toolchain

`compact` also handles certain Go ELF files with the section table near the start. In the [Go toolchain experiment](compact.md) ten tools shrank 6.96% in total and two clean builds produced identical executables.

## 2.0.0-dev.15 · Removing JSON copies in JavaScript record arrays

The `owned-json` rule checks field values in a new array unused elsewhere. In the [two-stage experiment](json-copy.md) the Node.js source candidate passed selection on both inputs. Bun had too few winning pairs on the smaller input.

## 2.0.0-dev.16 · Protecting latency in paired runs

In addition to requiring no rise in median p95 or p99, `--sustain-latency` requires the candidate to be no slower than the original command in at least two thirds of paired runs for each percentile. This extends the speed and memory pairing rule to tail latency. The condition tightened while time, memory and CPU selection thresholds stayed unchanged.

New reports record the `latency_pairs` policy and pair count for each percentile. `verify` recalculates them from raw samples. Older reports without the field still verify under the previous median rule. A unit check now rejected a candidate with improved median p95/p99 but only 3/5 passing pairs.

In the [existing five-run products API record](../benchmarks/products-selection.json) the Bun candidate improved medium-load p95 in only 2/5 paired runs. The median rose too, so the earlier decision that kept the original command stood. Low- and high-load p95 counts were 4/5 and 5/5 respectively. The p99 counts were 3/5, 4/5 and 5/5. This reassessment makes no new speed or memory claim.

## 2.0.0-dev.17 · Stabilizing the PSS sampling interval

Server PSS sampling now advances from the previous scheduled time. The previous calculation added the time to read the process tree via `/proc` to each interval. For example, a requested 25 ms interval systematically ran longer by the read cost. If reading takes less than the interval the new calculation excludes this cost from the cadence. If reading overruns the interval it waits a full interval after completion to avoid burdening the server with consecutive samples.

A timing-only check kept the next target at 10.025 seconds for a 25 ms interval and a 6 ms read. For a 30 ms overrun it moved the target to 10.055 seconds. Sustained load, PSS peak selection and selection thresholds stayed unchanged. This change targets sampling frequency accuracy and makes no speed or memory claim.

## 2.0.0-dev.18 · Trying the next candidate during confirmation

With `--confirm-limit`, candidates passing initial selection can be [confirmed separately](confirmation.md). The default limit is one candidate. We archived raw data from the [five-hour API experiment](soak-test.md). `soak-report` separates total correct responses from responses included in comparisons.

## 2.0.0-dev.19 · Measuring load and idle time in one process

`idle-report` reports memory retained by the server after repeated requests and CPU cost per load. The [products API experiment](idle-memory.md) compares four load and idle cycles without restarting the server.

## 2.0.0-dev.20 · Low-memory settings with fixed table rewriting

On Node.js Tavu can try the fixed table rewrite with the V8 size setting. In the [products API measurement](idle-memory.md) both runtimes increased throughput and cut CPU time per request. At the end of idle time Node.js used less memory and Bun more. [Tavu Tabs](chrome-v2.md) narrows the scan through the Chrome query and locates the cursor by binary search among sorted candidates.

## 2.0.0-dev.21 · CPU and latency by load level

`latency-report` calculates differences in speed, peak PSS, CPU per request and p99 latency from raw data in four-run API experiments. The [three-load experiment](products-low.md) and automatic selection ran on separate machines. HTML selection explanations show gains just below the 3% limit more precisely. The [Chrome experiment](chrome-v2.md) also measured process sharing among tabs.

## 2.0.0-dev.22 · Generating rows by category

In programs filtering a fixed numeric table by the remainder after dividing the row number, Tavu can generate only the requested group. The [products API experiments](products-stride.md) used the original command and previous cache as separate references. The [Chrome experiment](chrome-v2.md) added a third profile that inspects tabs without discarding them.

## 2.0.0-dev.23 · Two JavaScript candidates from one parse

One JavaScript process prepares two source copies of the same table. The [four-command experiment](products-matrix.md) measures the source rewrite and runtime setting separately. It also records anonymous and file-backed memory at peak PSS. [Tavu Tabs](chrome-v2.md) queries permission once per origin within a scan.

## 2.0.0-dev.24 · Removing intermediate lists from generators

The single-return patterns `sum(list(expression for i in range(...)))` and `sum(tuple(expression for i in range(...)))` sum the generator directly without building an intermediate list or tuple. The expression is limited to the counter, integer constants and existing safe integer operations. Filtered, nested and asynchronous generators are rejected. Binding `sum`, `range` or the container name disables rewriting. Elements are generated and summed in the same order. Equivalence excludes out-of-memory behavior specific to the intermediate container.

In a [seven-run local measurement](../benchmarks/generator-sum-python.json) the million-element example’s median wall time fell from 114.128 to 86.436 ms, CPU time from 113.149 to 86.128 ms and peak RSS from 44.1 to 7.9 MiB. The candidate ran faster in all seven paired runs and every output matched the original program byte for byte. We pinned measurement to two logical processors on the same machine. Results are specific to this example and Python 3.11.8.

## 2.0.0-dev.25 · Stabilizing foreground PSS sampling

Foreground process-tree sampling with `measure --tree-ms` now advances from the previous scheduled time, using the same fixed-cadence rule as sustained server measurements. Previously each `/proc` tree read delayed the next foreground sample by its own cost. Reads that complete within the interval no longer reduce the requested sample frequency; an overrun still waits a full interval before sampling again to avoid back-to-back measurement load.

A deterministic timing check covers both a 6 ms read within a 25 ms interval and a 30 ms overrun. The process-tree memory test and sustained-selection tests remain unchanged. Selection thresholds did not change, and this measurement correction makes no speed or memory claim.

## 2.0.0-dev.26 · Separating Chromium return latency classes

The four-trial Chromium summary now reports return medians separately for discarded and retained tabs, plus their within-trial difference when both classes are present. The existing combined median remains for compatibility. Empty classes are represented by `null` instead of being mixed with another class.

In the archived twelve-tab experiment with the budget enabled, six discarded and reloaded tabs returned in 92.1 ms and six retained tabs in 105.7 ms on average. The −13.6 ms difference does not measure a causal reload benefit: tabs were activated sequentially and each timing includes target lookup, DevTools attachment and two animation frames. This reporting change preserves every selection threshold and makes no new browser performance claim.

## 2.0.0-dev.27 · Rejecting inconsistent Chromium return records

The four-trial Chromium summary now requires every tab return duration to be positive and finite and every discard and reload marker to be boolean. For automatic tab-budget experiments, the reported discard and reload totals must equal the counts reconstructed from individual tab returns. Explicit renderer experiments remain compatible because their older records do not contain top-level totals.

All three archived experiment sets still summarize to the previous memory and latency values. Regression checks reject a changed total, a non-finite duration and a numeric value in place of a boolean state. Selection thresholds and browser behavior did not change.

## 2.0.0-dev.28 · Verifying explicit Chromium discards

Explicit renderer experiments now require all four requested tabs to report both `discarded: true` and `reloaded: true` on return. A successful discard request alone is insufficient because the later page state is the evidence used by the comparison. Automatic tab-budget experiments retain mixed discarded and retained classes.

The archived four-trial renderer experiment still reports the previous 29.538% memory reduction. Regression checks independently turn one discard marker and one reload marker false and require the summary to reject each archive. Browser behavior and selection thresholds did not change.

## 2.0.0-dev.29 · Validating Chromium memory samples

The four-trial Chromium summary now requires every memory value entering the final median, and the recorded median itself, to be positive and finite. Recomputing a median alone was insufficient because matching negative or infinite raw and reported values could previously pass equality checks and produce a meaningless reduction.

The archived automatic experiment still reports the previous 32.163% memory reduction. Regression checks replace the complete final window and its median with either −1 or infinity and require both archives to be rejected. Sampling windows, selection thresholds and reported performance values did not change.

## 2.0.0-dev.30 · Validating Chromium CPU counters

Automatic Chromium summaries now require the cumulative CPU values at the beginning and end of the observation to be finite, non-negative numbers, with the final counter no lower than the initial counter. Previously a decreasing, infinite or boolean endpoint could produce a negative or invalid idle CPU result.

The archived four-trial experiment still reports 4.78 seconds with the budget off and 5.08 seconds with it on. Regression checks reject a backward counter, infinity and a boolean endpoint. Sampling, browser behavior and selection thresholds did not change.

## 2.0.0-dev.31 · Validating Chromium process counts

Chromium summaries now require the final browser process count to be a positive, non-boolean integer. Explicit renderer experiments additionally require an integer renderer count between zero and the total browser process count. Previously negative values, booleans or more renderers than processes could enter the reported means.

The archived explicit experiment still reports 11 → 7 renderer processes when transient retention is disabled. Regression checks reject boolean and negative process counts, plus negative and excessive renderer counts. Browser behavior, samples and selection thresholds did not change.

## 2.0.0-dev.32 · Validating Chromium sample timelines

Automatic Chromium summaries now require every elapsed sample time to be a finite, non-negative number and the sequence to increase strictly. The final observation must still reach 705 seconds. We intentionally do not require a fixed cadence or exact sample count because collection work can vary between samples.

The archived four-trial experiment still reports the previous RAM, CPU and return metrics. Regression checks reject equal, backward, infinite and boolean elapsed values. The final-window boundary, browser behavior and selection thresholds did not change.

## 2.0.0-dev.33 · Requiring final-window coverage

Automatic Chromium summaries now require the samples used for the final memory median to span at least 20 seconds of the nominal last-30-second window. This prevents a single late sample, or a tight cluster near 705 seconds, from being presented as a window median. The check does not require a fixed cadence or exact sample count.

The archived experiments contain seven final samples per trial and cover 25.79–27.15 seconds. Their RAM results remain unchanged. A regression check removes samples before 695 seconds, recomputes the recorded median and confirms that the shortened archive is still rejected. Browser behavior and selection thresholds did not change.

## 2.0.0-dev.34 · Restricting Chromium memory metrics

Chromium summaries now accept only the two memory fields emitted by the benchmark harness: macOS process footprint in `footprint_kib` and Linux anonymous RSS in `anon_rss_kib`. Previously four consistently relabelled trials could select another positive numeric field such as cumulative CPU seconds, recompute the recorded median and present that value as KiB.

All three archived experiment sets still summarize to their previous RAM, CPU and return values. A regression check relabels all four automatic trials as `cpu_seconds`, recomputes each recorded median from that field and requires the summary to reject the archive. Browser behavior and selection thresholds did not change.

## Open work

1. Develop a candidate reducing cache cost at one concurrent request on the products API.
2. Repeat single-process memory measurements over longer load and idle intervals.
3. Develop measured candidates for runtimes beyond Node.js and Bun.
4. Record elapsed time in future explicit renderer trials and validate the post-discard sampling window; the legacy archive cannot prove its cadence retroactively.
