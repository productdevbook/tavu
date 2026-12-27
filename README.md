# Tavu

**Early software** · Linux · [macOS on Apple Silicon (experimental)](docs/macos.md) · [MIT](LICENSE)

Tavu is a command-line tool that tests ways to run your program faster **and** use less memory. It tries runtime settings, source rewrites or binary layouts on your inputs. Tavu writes a launcher for the winning command and leaves the original program unchanged.

This synthetic Python example builds a list of rows. The log is omitted.

```console
$ ./tavu optimize -o trial --runs 3 -- python3 example/rows.py 1000
…
$ ./trial/run
1000 47947
$ ./tavu verify trial
Files, medians and selection are consistent · release
```

`release` means Tavu kept the original. No candidate met the performance rules. A faster run alone can’t win. Output must match, time and memory must both fall across repeated runs, and median CPU time can’t rise.

<img src="docs/assets/hero.webp" width="800" alt="Same programs. Less to run. Chrome with 100 tabs uses 61% less RAM, Java javap 57% less RAM, a Node.js demo API 38% less CPU, and a Python Jinja workload takes 34% less time.">

## Quick start

On **Apple Silicon**, see the [macOS build and Chrome comparison](docs/macos.md). From a checkout with Python 3.11 or newer, try `python3 tavu.py optimize --tabs 24 --sites 3 -o trial -- '/Applications/Google Chrome.app'`.

On Linux, download the single-file x86-64 build from the [releases page](https://github.com/productdevbook/tavu/releases). It includes Python and was tested on Ubuntu 24.04.

```sh
curl -fLO https://github.com/productdevbook/tavu/releases/download/v0.1.0/tavu-linux
chmod +x tavu-linux
./tavu-linux doctor
```

You can also run `./tavu` directly from a checkout with Python 3.11 or newer and, on Linux, GNU time. Install the runtime for your program too. `doctor` lists available tools. If you downloaded the single file, use its path instead of `./tavu` in the examples.

**Use a trusted command that is safe to repeat.** Tavu runs it many times without isolation. File writes, network requests and other side effects happen each time. Use disposable data.

Try the example above, then put your own command after `--` and choose a new directory with `-o`. Open `trial/report.html` to see why candidates passed or failed. The raw runs are in `trial/report.json`. If a source rewrite wins, review `trial/change.diff`.

The launcher remembers the working directory and fixed arguments. It appends any arguments you pass later. To benchmark several inputs without fixing them in the launcher, use `--cases` with a [JSON array of argument lists](example/rows-cases.json). Use `--verify-cases` for separate inputs that check output without affecting the score.

## What Tavu tries

| Target | Candidates |
| --- | --- |
| Python | A different allocator and rewrites that remove repeated list copies or temporary collections in sums |
| Node.js | V8 size and young-generation settings, plus JavaScript rewrites such as replacing repeated array copies with appends |
| Bun | `--smol`, JavaScript rewrites and combinations of the two |
| Java | Serial garbage collection, alone or with tiered compilation limited to level 1 |
| Compiled Go | Parallelism and garbage collection settings when Tavu recognizes Go sections in the ELF file |
| Linux ELF | Smaller OpenMP thread pools when detected, or a new code layout with LLVM BOLT on eligible binaries |
| Chrome or Chromium | Renderer settings tested on local tabs in a temporary profile, including a [tab switching check](docs/chromium-switch.md) |

Tavu can also try glibc allocator settings. Source rewrites target specific patterns in standalone scripts. Use `--no-source` to skip them or `--no-bolt` to skip binary rewrites.

## How a command wins

For ordinary commands, Tavu checks successful runs against the original’s stdout and stderr using SHA-256. With `--output-file` it also checks the named file. If any input produces neither stdout nor nonempty file content, Tavu keeps the original.

Tavu varies the running order over seven rounds by default. A candidate must pass all three tests on **every measured input**.

1. Median elapsed time and median peak memory each fall by at least 3%.
2. Median CPU time stays the same or falls.
3. Both time and memory fall in the same round in at least two thirds of the paired runs.

Use `--goal speed` or `--goal memory` when one matters more. The target must still improve by at least 3%, and the other measure may rise by at most 5%. Memory mode also allows up to 5% more CPU time. See the [goal rules and measurements](docs/goals.md).

With the default goal, Tavu minimizes the geometric mean across inputs of the time ratio multiplied by the memory ratio. Both ratios use the original as the baseline. Add `--confirm-runs 5` to repeat the comparison in five fresh rounds before accepting a winner. See the [selection code](tavu_core/optimize.py).

Memory defaults to peak resident set size (RSS). For a process tree, `--tree-ms 10` samples proportional set size (PSS) every 10 ms, dividing shared pages among processes. Sampling can miss short peaks.

## Recorded results

Times and memory figures are medians for the workloads shown. The synthetic examples deliberately exercise particular code patterns. They don’t predict typical gains.

| Workload and evidence | What happened |
| --- | --- |
| [Chrome 149, 100 local tabs across four sites](benchmarks/chromium/hundred.json) | A target of six renderer processes cut the sum of anonymous RSS from 3,380 to 1,326 MiB and time until all tabs were ready from 2.25 to 1.63 s, winning all five rounds. Chrome ran headless. With 24 tabs on 24 different sites, Tavu [kept the default](docs/chromium-switch.md). |
| [Node.js demo API, 64 connections](docs/products-low.md) | A source rewrite with `--optimize-for-size` used 37.9% less CPU per request and 4.6% less peak PSS, and served 58.7% more requests per second in a direct comparison. In a separate selection run, Tavu **kept the original** because memory fell by 2.996%, just under the 3% rule. |
| [Java disassembler (javap), two batches of four library classes](benchmarks/runtime-namespace/javap-both.json) | Limiting compilation and using serial GC cut elapsed time from 232 to 164 ms and 256 to 173 ms, and peak RSS from 164.4 to 71.2 MiB and 171.8 to 74.1 MiB, in seven confirmation rounds. These are short JVM jobs. |
| [Acorn on Node.js](benchmarks/runtime-namespace/acorn-both.json) and [gofmt](benchmarks/runtime-namespace/gofmt-both.json) | **Kept both originals** with all three goals. |
| [Node.js, synthetic aggregation of 850,000 records](docs/json-copy.md) | Avoiding a JSON copy cut elapsed time from 1,223.5 to 444.2 ms and peak PSS from 27.5 to 17.6 MiB in five confirmation rounds. |
| [Bun, same synthetic aggregation](benchmarks/aggregate-bun.json) | **Kept the original.** At 250,000 records the candidate won only three of five confirmation pairs. A [later run](docs/confirmation.md) passed. |
| [Linux tools on 1.2 million generated lines](benchmarks/real/joint/summary.json) | **Kept all six originals** after nine rounds each for gzip, sort, mawk, sed, zstd and bzip2. |

### Ten open source projects

We also used the measurement code to test hand-written patches. For ten Python and JavaScript libraries, we fixed the versions, workloads and acceptance rule first, then profiled each one and patched an expensive function. **Six patches passed and four were rejected.** This trial required a gain in time or memory, not both. No patch cut peak memory by 3%.

| Project | Median time |
| --- | ---: |
| [Jinja](findings/jinja/) | -34.1% |
| [JMESPath](findings/jmespath.py/) | -21.2% |
| [attrs](findings/attrs/) | -16.5% |
| [Parso](findings/parso/) | -10.8% |
| [TinyDB](findings/tinydb/) | -7.2% |
| [fast-deep-equal](findings/fast-deep-equal/) | -5.0% |

Each figure covers one workload at one pinned version, over seven pairs. Some overlap with existing upstream work. The patches have not been submitted upstream. Every package in [findings](findings/) holds the cause, raw runs and a reproduction command, including the rejected ones.

## Limits and safety

Matching output only covers the tested inputs and observed streams or file. Tavu can’t check every side effect. Run your own tests before adopting a change. Avoid secrets in arguments and error messages because launchers and reports can retain them.

`verify` checks saved files, medians and the decision without running the program. It can’t check external dependencies. Rerun the comparison when inputs, hardware or runtimes change. Background load and startup costs can dominate short jobs.

## Other commands

- `inspect` reads executable headers. `analyze` scans files without running them.
- `measure`, `profile` and `compare` run workloads. `report` turns saved results into offline HTML.
- `compact` strips symbols into a smaller ELF copy. `binary`, `memory`, `tune` and `wasm` handle specialized optimization tasks.
- For servers, `optimize --probe` requires a test client that checks responses and prints stable output. Use `soak-report`, `idle-report` and `latency-report` to read the corresponding experiments.

See the detailed guides to [experiments](docs/experiments.md), [build tools](docs/build.md) and [confirmation runs](docs/confirmation.md).

## Development

Run the tests from the checkout. Coverage of optional features depends on installed tools such as Node.js, GCC, G++, binutils, LLVM BOLT and elfutils.

```sh
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
```

Start with the [CLI](tavu.py), [measurement code](tavu_core/measure.py) and [benchmark archives](benchmarks/).

The build needs GCC and G++ for the native helpers and [uv](https://docs.astral.sh/uv/) for the single-file package.

```sh
python3 scripts/native.py
python3 scripts/build.py
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
```

## Contributing

All contributions are welcome: bug reports, fixes, new candidates, support for more runtimes, documentation and measurements from your own programs. Small changes and first contributions count too.

Open an [issue](https://github.com/productdevbook/tavu/issues) to report a problem or discuss an idea, or send a pull request directly. Please run the tests above first. For a performance change, include the command, the environment and the raw `report.json`. Results where the original wins are just as useful.

## License

[MIT](LICENSE). The bundled Acorn parser keeps its own [MIT license](tavu_core/vendor/acorn.LICENSE).
