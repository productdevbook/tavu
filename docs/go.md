# Speed and memory in compiled Go programs

Tavu looks for `.go.buildinfo` together with either `.gopclntab` or `.data.rel.ro.gopclntab` in Linux ELF files. Detection requires only `readelf`. Neither source code nor a Go installation is necessary. If section names have been removed or the check is unavailable, Tavu uses the generic ELF path.

```bash
./tavu optimize --no-bolt --tree-ms 10 --runs 7 -o result -- ./program data.txt
./tavu verify result
```

Of the `GOMAXPROCS` values 1, 2 and 4, Tavu tries only those below the number of logical processors available to the process. This limits how many processors can execute Go code simultaneously. The total operating system thread count may differ. `GOGC=50` is a separate candidate. More frequent garbage collection can lower memory use while increasing CPU time.

If `GOMAXPROCS` is set at measurement start, Tavu skips parallelism candidates. If `GOGC` or `GOMEMLIMIT` is set, it skips the garbage collection candidate. For Go programs without a `.dynamic` section it skips glibc settings and OpenMP scanning. `--no-bolt` disables only machine code rearrangement.

The selected setting goes into the launcher in the results directory. The original file stays unchanged. For each input median time and peak memory must fall at least 3%, CPU time must not rise and both time and memory must fall in at least two thirds of paired runs. Repeat the experiment when the machine or processor limits change.

## Experiment with real Go tools

We used Go 1.27.1 on Linux x86-64. Jobs were restricted to logical processors 0–3 and 6–9. Other jobs ran on this local machine. Sampling interval was 10 ms. The experiments disabled machine code changes. Table cells show original → candidate medians.

- [gofmt](../benchmarks/go-format.json) formatted net/http and encoding/json for seven rounds each. Only verification used go/types. No source files were written.
- The [Go compiler](../benchmarks/go-compile.json) compiled encoding/json and go/types for five rounds each. Only verification used unicode. Timings exclude dependency compilation. Each run checked the object file SHA-256 digest alongside standard output and error streams.

### GOMAXPROCS=2 comparison

| Program | Input | Time (ms) | CPU (ms) | Peak PSS (MiB) |
|---|---|---:|---:|---:|
| gofmt | net/http | 572.1 → 539.4 | 601.1 → 523.5 | 47.4 → 32.1 |
| gofmt | encoding/json | 463.3 → 547.8 | 450.0 → 410.6 | 35.7 → 25.9 |
| compile | encoding/json | 233.8 → 256.2 | 185.2 → 184.0 | 51.1 → 46.2 |
| compile | go/types | 3,998.8 → 5,070.8 | 3,442.3 → 3,399.0 | 191.9 → 173.4 |

With this setting gofmt used 32.3% and 27.5% less memory on the two inputs. The second input took 18.2% longer. On both compiler inputs memory fell about 9.6% while time rose 9.6% and 26.8%. No candidate met the criteria on all inputs. Tavu selected the original command for both programs. In a separate check, `cmp` compared three object files produced with the original setting and `GOMAXPROCS=2` by processes pinned to two logical processors. They matched.

### Reproduction

The following scripts require Go and a fresh results directory each. Adjust the processor list for your machine. The compilation experiment refers to dependencies in the local Go cache. Prepare the experiment again if the cache is cleared.

```bash
taskset -c 0-3,6-9 scripts/bench_go.sh go-format
taskset -c 0-3,6-9 scripts/bench_go_compile.sh go-compile
```

## Combined settings in 2.0.0-dev.12

The pilot selects up to two parallelism limits saving at least 10% peak memory on every input. Ranking uses each candidate’s worst time ratio. Tavu retries these settings with `GOGC=150`. The aim is to shorten elapsed time with less frequent garbage collection while retaining memory savings. These extra candidates require the `GOGC=50` trial to have passed output checks. Tavu skips combinations if `GOMAXPROCS`, `GOGC` or `GOMEMLIMIT` is already set or `--no-combine` is supplied.

A [seven-run search on the same gofmt job](../benchmarks/go-pairs.json) tried two combinations. With `GOMAXPROCS=2 GOGC=150` encoding/json time fell 20.0% and net/http time rose 8.1%. No common candidate won for both inputs.

We also tested this combination in a [nine-run comparison](../benchmarks/go-confirm.json) with the same inputs. The order of the two versions changed. Times may fluctuate because other local jobs continued running. Values show original → combined setting.

| Input | Time (ms) | CPU (ms) | Peak PSS (MiB) | Joint time and memory gains |
|---|---:|---:|---:|---:|
| net/http | 594.6 → 754.9 | 585.4 → 500.2 | 45.3 → 33.4 | 1/9 |
| encoding/json | 563.1 → 503.8 | 452.3 → 385.4 | 31.9 → 27.6 | 6/9 |

Only the second input passed all selection criteria. Peak memory and CPU time fell on both inputs. The first job took 27% longer to finish. We chose the candidate manually for this extra experiment. When automatic selection keeps the original command, `--confirm-runs` does not start the second stage.

```bash
taskset -c 0-3,6-9 scripts/bench_go.sh new-go
taskset -c 0-3,6-9 scripts/confirm_go.sh new-go
```
