# Selecting runtime settings by goal

`./tavu optimize --goal speed --confirm-runs 5 -o result -- node app.js` searches for a setting that finishes sooner. `./tavu verify result` checks the decision without running the program. With no goal specified Tavu looks for time and memory gains together.

Each limit applies separately to each measured input. Medians are compared with the original command on the same input.

| Goal | Time | Memory | CPU time | Must fall in at least two thirds of paired runs |
|---|---|---|---|---|
| `both` | At least 3% lower | At least 3% lower | Cannot rise | Time and memory in the same run |
| `speed` | At least 3% lower | At most 5% higher | Cannot rise | Time |
| `memory` | At most 5% higher | At least 3% lower | At most 5% higher | Memory |

Tavu ranks passing candidates by the ratio of the target metric to its original value. For `both` it multiplies time and memory ratios. It selects the candidate with the lowest geometric mean across inputs. The first candidate stays ahead in a tie. Chromium applies the same rules using total anonymous RSS.

With `--confirm-runs` fresh measurements must also meet the same criteria. With `--sustain-seconds` elapsed and CPU times are per successful request. Memory is sampled peak server tree PSS. `--sustain-latency` adds a condition for every goal. Neither p95 nor p99 medians may rise. Each must stay at or below the original in at least two thirds of paired runs.

`report.json` and `manifest.json` record the goal. For older bundles where neither has a goal, `verify` recalculates the decision using `both`. File digests and goal comparison detect accidental changes. The bundle is unsigned.

## Additional settings

We added one independent candidate per runtime for `speed` and `memory`. Tavu skips a candidate if the same setting appears in the command, input arguments or environment.

| Runtime | Extra candidate | Why try it? |
|---|---|---|
| OpenJDK 21 | `-XX:TieredStopAtLevel=1` | Limits compilation cost for short jobs while leaving garbage collector selection to the JVM. |
| Node.js 24 | `--single-threaded-gc` | Disables V8 background garbage collection work. CPU time may fall and pauses may lengthen. |
| Bun 1.5 | `BUN_JSC_useConcurrentGC=false` | Disables concurrent garbage collection in JavaScriptCore. This internal setting depends on the version. |
| Go 1.27 | `GOGC=150` | A higher growth target than the default 100 can mean less frequent garbage collection and more memory use. |

We checked settings on installed versions with these commands.

```bash
java -XX:+PrintFlagsFinal -version
node --v8-options
bun --help
BUN_JSC_useConcurrentGC=false BUN_JSC_dumpOptions=2 bun -e 'console.log(1)'
go doc runtime
```

Bun help lists low-memory mode `--smol`. The JavaScriptCore option dump showed the extra setting on by default and off in the trial. Tavu also checks `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS` and `_JAVA_OPTIONS` for Java and `NODE_OPTIONS` for Node.js. For Go, setting `GOMEMLIMIT` or `GOGC` skips garbage collection candidates.

With a single goal we select the runtime setting to combine with code by the worst target ratio in the pilot. Each input must gain at least 3%. By the same criterion we try up to two Go parallelism limits with `GOGC=150` for speed or `GOGC=50` for memory. The default goal follows the [previous rule](go.md). The pilot does not count toward selection.

## Functional check with real tools

The [experiment script](../scripts/bench_goals.py) tries `both`, `speed` and `memory` in order on each tool. It remeasures the original command for each goal. Source rewriting and BOLT are off. Measurements cover elapsed time, CPU time and peak RSS. Standard output and error stream SHA-256 digests must match the original command. The last column’s input is for output checks only.

| Tool | First input | Second input | Separate verification |
|---|---|---|---|
| OpenJDK 21.0.13.1 javap -c | HashMap, ArrayList, TreeMap, Arrays | String, Math, BigInteger, BigDecimal | java.io.Closeable |
| Acorn 8.18.0 on Node.js 24.22.1 | dist/acorn.mjs | dist/acorn.js | dist/bin.js |
| Go 1.27.1 gofmt | net/http | encoding/json | go/types |

Supply the Acorn package directory as the second argument. After building, the first trial checks setup with small inputs. The second runs three repetitions with the table inputs. If a candidate passes initial selection it tests the best one with three fresh runs.

```bash
python3 scripts/native.py
python3 scripts/bench_goals.py rehearsal node_modules/acorn --small --runs 3
python3 scripts/bench_goals.py check node_modules/acorn --runs 3
```

### Namespace results

We ran nine experiments with the same tool versions in an `ubuntu:24.04` container on a Namespace 8x16 machine. Initial selection and confirmation each used seven runs. No other jobs ran on the machine. The command was `python3 scripts/bench_goals.py result node_modules/acorn --runs 7`. The bundles containing the [nine raw reports](../benchmarks/runtime-namespace/) passed `tavu verify`.

| Tool | both | speed | memory |
|---|---|---|---|
| javap | client | client | client |
| Acorn | Original | Original | Original |
| gofmt | Original | Original | Original |

For javap, `client` also won confirmation for every goal. Values are confirmation medians in original → candidate order.

| Goal | Input | Time (ms) | CPU (ms) | Peak RSS (MiB) |
|---|---|---:|---:|---:|
| both | First | 232 → 164 | 701 → 307 | 164.4 → 71.2 |
| both | Second | 256 → 173 | 783 → 314 | 171.8 → 74.1 |
| speed | First | 224 → 154 | 668 → 290 | 164.2 → 70.9 |
| speed | Second | 243 → 160 | 746 → 294 | 171.3 → 74.5 |
| memory | First | 257 → 173 | 766 → 320 | 164.6 → 71.2 |
| memory | Second | 252 → 173 | 788 → 313 | 171.7 → 74.2 |

- The new `tier-one` candidate passed the first stage for javap under `speed` and `memory`. It lost because `client` ranked higher.
- In the gofmt `speed` measurement the new `GOGC=150` candidate cut time by 6.6% and 4.7% and won all seven paired runs. On the second input memory rose 10.6%, exceeding the 5% limit and disqualifying it.
- In the gofmt `memory` measurement `GOMAXPROCS=1` reduced memory by 45.8% and 26.7% while multiplying time by 3.3 and 2.0.
- No Acorn setting gained 3% on both inputs.

On these three tools the new goals produced the same selections as `both`.

### Local decisions

This initial check ran on a busy shared machine. Use the Namespace measurement above for performance results. The cells below show which setting the launcher received in local two-input runs. The [raw reports](../benchmarks/runtime-local/) include each goal’s own original command, candidates and confirmation runs where applicable. All nine bundles passed `tavu verify`.

| Tool | both | speed | memory |
|---|---|---|---|
| javap | client | client | client |
| Acorn | Original | Original | Original |
| gofmt | Original | Original | Original |

- For javap, all three confirmation comparisons selected `client`. This candidate combines `-XX:TieredStopAtLevel=1` and `-XX:+UseSerialGC`. The newly added standalone compilation limit lost.
- In the [Acorn memory check](../benchmarks/runtime-local/acorn-memory.json) `v8-small` reduced RSS by more than 3% on both inputs. It failed because elapsed time rose 9.4% on the first input and CPU time rose 7.4% on the second.
- In the [gofmt speed check](../benchmarks/runtime-local/gofmt-speed.json) `GOMAXPROCS=4` reduced both median times. Only one of three paired runs was faster on each input. In the [memory check](../benchmarks/runtime-local/gofmt-memory.json) `GOMAXPROCS=1` reduced RSS by 44.0% and 33.8% while increasing time by 46.2% and 27.0%.

None of the new independent settings won these checks. Do not use the decisions to compare speed across machines or different goal runs.
