# Tavu

[Türkçe](README.tr.md) · **Pre-2.0 development software** · Linux only

Tavu is a command-line tool that tests ways to run your program faster **and** use less memory. It tries runtime settings, source rewrites or binary layouts on your inputs. Tavu writes a launcher for the winning command and leaves the original program unchanged.

This synthetic Python example builds a list of rows. The log is omitted. CLI messages are in Turkish.

```console
$ ./tavu optimize -o trial --runs 3 -- python3 example/rows.py 1000
…
$ ./trial/run
1000 47947
$ ./tavu verify trial
Dosyalar, medyanlar ve seçim tutarlı · release
```

`release` means Tavu kept the original. No candidate met the performance rules. A faster run alone can’t win. Output must match, time and memory must both fall across repeated runs, and median CPU time can’t rise.

<img src="docs/assets/hero.webp" width="520" alt="Tavu photo finish. Three greyhounds race side by side and only the red one reaches the tape.">

## Quick start

From the repository root on Linux, use Python 3.11 or newer and GNU time. Install the runtime for your program too. The Python example above needs no compiler.

```sh
python3 scripts/build.py
./dist/tavu doctor
```

The build creates a Python executable archive at `dist/tavu`. You can also run `./tavu` directly from the checkout. `doctor` lists available tools.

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

Among qualifiers, Tavu minimizes the geometric mean across inputs of the time ratio multiplied by the memory ratio. Both ratios use the original as the baseline. Add `--confirm-runs 5` to repeat the comparison in five fresh rounds before accepting a winner. See the [selection code](tavu_core/optimize.py).

Memory defaults to peak resident set size (RSS). For a process tree, `--tree-ms 10` samples proportional set size (PSS) every 10 ms, dividing shared pages among processes. Sampling can miss short peaks.

## Recorded results

Times and memory figures are medians for the workloads shown. The synthetic examples deliberately exercise particular code patterns. They don’t predict typical gains.

| Workload and evidence | What happened |
| --- | --- |
| [Java disassembler (javap), first batch of ten library classes](benchmarks/javap-batch.json) | Limiting compilation and using serial GC reduced both time and memory in eight of nine pairs. Peak RSS fell from 174,272 to 83,820 KiB. This was a short JVM job. |
| [Node.js, synthetic aggregation of 850,000 records](docs/json-kopya.md) | Avoiding a JSON copy cut elapsed time from 1,223.5 to 444.2 ms and peak PSS from 27.5 to 17.6 MiB in five confirmation rounds. |
| [Bun, same synthetic aggregation](benchmarks/aggregate-bun.json) | **Kept the original.** At 250,000 records the candidate won only three of five confirmation pairs. A [later run](docs/dogrulama.md) passed. |
| [Linux tools on 1.2 million generated lines](benchmarks/real/joint/summary.json) | **Kept all six originals** after nine rounds each for gzip, sort, mawk, sed, zstd and bzip2. |

## Limits and safety

Matching output only covers the tested inputs and observed streams or file. Tavu can’t check every side effect. Run your own tests before adopting a change. Avoid secrets in arguments and error messages because launchers and reports can retain them.

`verify` checks saved files, medians and the decision without running the program. It can’t check external dependencies. Rerun the comparison when inputs, hardware or runtimes change. Background load and startup costs can dominate short jobs.

## Other commands

- `inspect` reads executable headers. `analyze` scans files without running them.
- `measure`, `profile` and `compare` run workloads. `report` turns saved results into offline HTML.
- `compact` strips symbols into a smaller ELF copy. `binary`, `memory`, `tune` and `wasm` handle specialized optimization tasks.
- For servers, `optimize --probe` requires a test client that checks responses and prints stable output. Use `soak-report`, `idle-report` and `latency-report` to read the corresponding experiments.

Most detailed guides are in Turkish, including [experiments](docs/deneyler.md), [build tools](docs/derleme.md) and [confirmation runs](docs/dogrulama.md).

## Development

Run the tests from the checkout. Coverage of optional features depends on installed tools such as Node.js, GCC, G++, binutils, LLVM BOLT and elfutils.

```sh
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
```

Start with the [CLI](tavu.py), [measurement code](tavu_core/measure.py) and [benchmark archives](benchmarks/).
