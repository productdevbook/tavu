# ELF, CMake and Chromium with Tavu

Tavu processes compiled Linux x86-64 and eligible ARM64 ELF programs with LLVM BOLT. It needs no source code. It preserves the input and produces a new executable. Python 3.11+ is required.

## Quick start

Install dependencies on Ubuntu 24.04. The distribution package excludes BOLT dependencies.

```bash
sudo apt install python3 bolt-18 binutils time elfutils
./tavu ./program -o ./program.tavu
```

By default Tavu does not run the target program. BOLT inspects machine code and applies local optimizations such as eliminating redundant branches and jumps. File size may increase. Existing output files are never overwritten.

### Inspecting macOS and Windows programs

From the source directory `tavu.py inspect` reads x86-64 and ARM64 program headers without running the target. It supports 64-bit Mach-O and universal Mach-O on macOS and PE32+ on Windows. Inspection requires only Python 3.11+.

macOS example

```bash
python3 tavu.py inspect /bin/ls
```

Windows PowerShell example

```powershell
python tavu.py inspect "$env:SystemRoot\System32\cmd.exe"
```

In JSON output `format` shows the file format, `bytes` the file size and `architectures` the detected architectures. With multiple architectures `arch` is `universal`. The `blocked` field explains why BOLT rewriting is unavailable for these formats. Header inspection does not verify that a file can run. Linux ELF report fields stay unchanged.

### Comparing code sections

The `images` array has one record for PE32+ and single-architecture Mach-O programs and one per slice for universal Mach-O. An architecture may have multiple slices. In each record `arch` identifies the architecture and `code_sections` lists sections containing code. A section’s `name` is the short name from the header and `file_bytes` is the byte count on disk. PE sizes include alignment padding.

| Format | Symbol table | Additional information |
| --- | --- | --- |
| Mach-O | `symbol_records` | `function_starts_bytes` is the byte count of the function starts table. |
| PE32+ | `coff_symbol_records` includes auxiliary records. | `exception_directory_bytes` is the exception directory size reported in the header. |

Two fields help interpret table sizes.

- For Mach-O, `function_starts_records` counts nonzero ULEB128 deltas in each slice’s `LC_FUNCTION_STARTS` table. It excludes the terminator and padding. Tables exceeding 4 MiB, missing a terminator or exceeding the 64-bit limit yield `null`.
- For PE32+, `exception_directory_records` is the record count calculated from exception directory size. Records are 12 bytes on x64 and 8 bytes on ARM64. If the directory does not fit in one section’s on-disk data or its size does not divide into whole records, the result is `null`. Record contents are not verified.

An absent or zero-size table gives a count of zero. These values cannot establish function count or execution time. For example, code sections may be visible even when a program stripped of COFF symbols has zero records. Inspection reads at most 4,096 load commands, 4 MiB of command data and 4,096 code sections per Mach-O slice.

### Batch inspection

```bash
python3 tavu.py analyze ./program.exe ./mac-program --report scan.json
python3 tavu.py report scan.json -o scan.html
```

`analyze` can list PE32+ and Mach-O programs in the same report. It sums on-disk code section sizes per architecture in `images[].code_section_bytes`. Universal program slices appear separately. Sizes may include padding.

The offline HTML report shows Mach-O and PE32+ results in a separate table. Click a code size to see that architecture’s sections from largest to smallest. A dash (-) means the format lacks the value or counting was impossible. Zero means no records were present.

These files have `scanner` set to `headers`. Without instruction decoding there is no `static_counts` output. ELF call statistics and `--reuse` cover only ELF inputs.

### Comparing sizes of two builds

```bash
python3 tavu.py analyze old/program.exe old/mac-program --report old.json
python3 tavu.py analyze new/program.exe new/mac-program --report new.json
python3 tavu.py report --size-diff old.json new.json -o diff.html
```

The first table subtracts sizes in the first report from those in the second. It shows file size in bytes for ELF, PE32+ and Mach-O. It also shows scanned `.text` section size for ELF and per-architecture code section sizes for PE32+ and Mach-O. File size includes code size. Size differences do not prove a speedup.

In ELF analysis `text_bytes` is the size of a single `.text` PROGBITS section in `readelf -SW` output. It excludes other executable sections. For example, two files of equal size on disk can have different `.text` sizes. If older reports lack this measurement or architectures differ, only file size is compared for the same program. Using an older ELF report with `analyze --reuse` fills the missing field without rescanning instructions.

Files match by name and format. Code section totals also match by architecture. Input order may change. Renames appear as removal and addition. Duplicate file or architecture keys within one report and analysis errors stop comparison. Both reports require at least one compiled program.

### Stripped programs

Tavu first searches for the program’s `.gnu_debuglink` name and `program.debug` in the program directory and its `.debug/` subdirectory. It also scans the system directory `/usr/lib/debug/.build-id/`. It never downloads automatically from the internet. Build IDs must match. If a GNU debuglink record exists, CRC32 must match too. These checks match files. Use only trusted files and directories.

```bash
./tavu inspect ./program
./tavu ./program --symbols ./archive/program.debug -o ./new
./tavu profile --symbols ./archive/program.debug -- ./program data.txt
./tavu optimize --symbols ./archive/program.debug -o trial -- ./program data.txt
```

An explicitly supplied mismatched symbol file is rejected before execution. Automatic search skips nonmatching files. Tavu merges symbols into a temporary copy with `eu-unstrip`. A separate file containing `.rela.text` can also support profiling and ARM64 rewriting. Some symbol packages lack this table. In `inspect`, `relocations` refers to the original program and `debug_relocations` to the detected symbol file.

If no separate symbols are found, Tavu tries BOLT’s experimental `--allow-stripped` path for files containing `.eh_frame`. Processing stops if BOLT reports no function changes in this mode. Functions can be missed or misidentified. Run the program’s own tests before distributing output.

### Measurement and automatic selection

Measure only trusted programs that terminate on their own and are safe to run repeatedly. Tavu provides no isolation. File, network and other side effects repeat every run.

```bash
./tavu /usr/bin/sort --best --arg=-n --arg numbers.txt -o ./sort.selection
./tavu ./program --bench --arg data.txt -o ./program.test
./tavu ./program --profile --arg data.txt --runs 9 -o ./program.profile
```

- `--best` measures and writes the recommended version to the destination. If gains fall short it supplies a copy of the original. It can be combined with profiling. Measurement requires repeatable standard output.
- `--bench` alternates the original program and candidate. `--profile` also runs a temporary instrumented version and rearranges frequently used code. Supply standard input as a file with --stdin. Use a separate `--arg` per argument, such as `--arg=--help`.
- `--goal cpu_seconds` is the default. `seconds` targets elapsed time and `peak_kib` targets peak RSS. The default uses the median of 7 measurements. Tavu recommends a candidate if the target improves at least 3% and other metrics regress at most 5%. These thresholds offer no statistical guarantee.
- In `recommended`, `release` means the original program and `bolt` the new file. Without `--best` the candidate is saved separately even when slower. A failed exit, 120-second per-program timeout (`--timeout`) or different standard output prevents saving. The output digest checks only the supplied input. It cannot verify file changes or all application behavior.
- Short jobs give noisy measurements. CPU time includes measurement tool overhead. Peak RSS does not show total memory for a multiprocess browser. Running from a temporary directory can affect programs that find libraries or data relative to their location.
- Windows PE, macOS Mach-O, 32-bit ARM and setuid/setgid are unsupported. ARM64 requires .rela.text. Foreign architectures allow only static rewriting. Profile mode requires both `.symtab` and `.rela.text`. BOLT may skip some functions. Run the original program’s tests on the new file too.

### Comparing multiple candidates

`--auto` runs the original program and candidates repeatedly. Use it only with trusted programs that are safe to repeat.

```bash
./tavu ./program --auto --arg data.txt -o ./program.selection
printf '%s\n' '[["-n","numbers.txt"],["-r","numbers.txt"]]' > inputs.json
./tavu /usr/bin/sort --auto --cases inputs.json -o ./sort.selection2
```

Each inner array holds command-line arguments for one run. File paths are relative to the current working directory. Use `[[]]` for a test without arguments. `--cases` and `--arg` are mutually exclusive.

- `bolt` tries local machine code adjustments. `inline` also tries inlining small functions at call sites and improving constant data and stack accesses.
- `profile` trains on all measured inputs only when suitable symbol and relocation tables exist. Multiple inputs require `merge-fdata`. Selection covers every input.
- For each candidate and input, divide the target median by the original program’s median. The equally weighted mean of these ratios must be at most 0.97. A rise exceeding 5% in CPU, elapsed time or peak RSS on any input disqualifies the candidate. Tavu writes the eligible candidate with the lowest mean. If none remain it copies the original file.
- Candidates that fail or produce different standard output are rejected. A change in the original program’s output stops processing. By default Tavu saves each run’s raw measurements, medians, file sizes and selection result by appending `.json` to the output path. Use `--report` for another path. Both report and output paths must be new.
- BOLT uses normal page alignment for files under 2 MiB. File size is outside the selection criteria.

## Trial

```bash
sudo apt install g++ cmake make
g++ -O2 -Wl,--emit-relocs example/*.cpp -o counter
./tavu ./counter --profile --arg 37
./counter.tavu 37
./tavu ./counter --auto --cases example/cases.json -o ./counter.selection
python3 -m unittest discover -s tests -v
```

### Automatic selection measurements

In `benchmarks/counter.json` median CPU time over 7 runs fell from 148.0 to 72.2 ms on input 37 and from 141.2 to 82.5 ms on input 812. Tavu selected `inline`. Peak RSS stayed at 7,424 KiB. File size rose from 18,600 to 31,472 bytes. This example makes many small function calls.

For `benchmarks/sort.json` we tested /usr/bin/sort on Ubuntu 24.04 with `-n` and `-r` on 250,000 lines of numbers. Tavu selected the original. Use the code below to generate the input in the same order.

```bash
python3 - <<'PYTHON' > numbers.txt
import random
rng = random.Random(12)
for _ in range(250000):
    print(rng.randrange(10**8))
PYTHON
```

### Sample measurement with one candidate

On Ubuntu 24.04 x86-64 we used 250,000 lines of random numbers, 7 measurements and the default CPU goal. We processed `grep` without symbols. For `sort` and `gzip` we used separate symbols from the same build. All standard outputs matched.

| Command | Original CPU (ms) | Candidate CPU (ms) | Original / candidate RSS (KiB) | Recommendation |
|---|---:|---:|---:|---|
| grep -c 12 | 8.24 | 8.30 | 2,432 / 2,432 | Original |
| sort -n | 193.47 | 193.25 | 20,864 / 20,736 | Original |
| gzip -cn | 177.87 | 179.13 | 1,664 / 1,920 | Original |

These examples showed no clear CPU gain. One workload may not represent other uses.

## Building from source

```bash
./tavu tune example counter counter --arg 37 --out trial
./trial/best 37
```

Parameters are the CMake project, target name and executable path in the build directory. Tavu measures GCC with -O3, profile-guided -O3 and LTO, and -Os and LTO. Use a new output directory. Results go to report.json. This mode also runs the program repeatedly.

## Chromium

You need a prepared Chromium src checkout and depot_tools. The [Linux build guide](https://chromium.googlesource.com/chromium/src/+/main/docs/linux/build_instructions.md) explains environment requirements.

```bash
./tavu chromium /path/src check
./tavu chromium /path/src build --jobs 2
./tavu chromium /path/src undo
```

`build` applies the patch and builds out/Tavu/chrome. On macOS, the executable is `out/Tavu/Chromium.app/Contents/MacOS/Chromium`. Use `apply` for the patch alone. The patch remains even if the build fails. `undo` reverts the source change.

With desktop Memory Saver enabled, Chromium counts loaded, idle hidden tabs every 30 seconds. Above six tabs it discards up to four of the oldest tabs Chromium allows. Reopening may reload the page. Protected, recently hidden and loading tabs can leave the count above target. Chromium’s existing timers also run.

See the [verified source revisions and paired experiment](chromium-patch.md#tested-source-revisions). We tested the selection method with mock Chromium objects. The [Apple Silicon build](renderer-release.md) passed a smoke test and four long trials.

### Launch a local Tavu Chromium build

After `build` succeeds, generate a launcher in a new directory. This step only writes the launcher and its persistent browser profile. Use the patched binary in `out/Tavu`. An unpatched browser can ignore unknown features.

```sh
./tavu chromium /path/src launcher -o "$HOME/tavu-browser" --release-renderers
```

On macOS open `Tavu Chromium.command` inside the new directory. On Linux execute `"$HOME/tavu-browser/run"`. Keep the launcher and its `profile` folder together. The launcher points to the local build and uses a separate profile with Memory Saver enabled at medium aggressiveness. The browser may reload inactive pages. To keep Chromium’s default renderer retention policy, omit `--release-renderers`. Releasing renderer processes can increase tab return latency. See the [measured tradeoff](renderer-release.md).

Choose a separate output directory for each configuration. Tavu refuses to overwrite an existing profile. Close the browser before moving the folder. The profile stores browsing history, cookies and other personal data. Keep it private.

[BOLT documentation](https://github.com/llvm/llvm-project/blob/main/bolt/README.md)

### Linux x86-64 scanner experiment

On Namespace with Ubuntu 24.04 and GCC 13.3 we scanned the Python 3.12.3 executable’s
`.text` section (772,350 instructions). The candidate reader uses 64 KiB
blocks and joins only lines crossing block boundaries.
In each series we measured eight rounds in alternating order after one warm-up round.
Both scanners produced byte-identical output with each method.

| Median time (ms) | Current -O3 | Candidate -O3 |
| --- | ---: | ---: |
| Prepared text, series 1 | 37.76 | 23.08 |
| Prepared text, series 2 | 34.27 | 22.33 |
| With objdump, series 1 | 395.43 | 403.36 |
| With objdump, series 2 | 376.14 | 382.98 |

Prepared text took 35–39% less time. However, median time including objdump
increased 1.8–2.0% in both series. Samples overlap and this single
input showed no gain in total time. We therefore
kept the current reader. On the current scanner `-Os` compared with `-O2`
shrank the file from 26,856 to 23,256 bytes but scanning prepared text
took about twice as long. We kept the build options unchanged.

[Raw measurements](../benchmarks/scanner-blocks.json) also include total time for 100
`/bin/true` calls. To repeat the experiment
use the sources at `bef6cdc` with Python 3.11+, GCC, GNU objdump and patch.
Run these commands at the repository root. They leave sources unchanged.

```sh
(
  set -eu
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  git show bef6cdc:native/core.cpp > "$work/base.cpp"
  patch -o "$work/candidate.cpp" "$work/base.cpp" < benchmarks/scanner-blocks.patch
  python3 scripts/bench_scanner_blocks.py "$work/candidate.cpp"
)
```

The tool compares against `native/core.cpp` in the working directory.
The baseline may therefore change in newer versions.

### Scanning multiple ELF files

On Namespace Linux x86-64 with 2 virtual CPUs and 4 GiB memory under Ubuntu 24.04
we scanned `python3`, `as`, `ld`, `bash`, `objdump` and `gcc` together.
For each setting we took six measurements in alternating order
after one warm-up round. Times include command startup and writing
the JSON report. Terminal output and report matched byte for byte every run.

| Concurrent jobs | Median time |
| ---: | ---: |
| 1 | 684.9 ms |
| 2 | 452.1 ms |
| 4 | 483.2 ms |

For these six files two jobs reduced total time by 34%. Results can vary
with file size and available CPU count. We measured decoding a single file with two jobs separately below. To reproduce the experiment behind the [raw measurements and input IDs](../benchmarks/analyze-jobs.json)
run the following commands at the repository root.

```sh
python3 scripts/native.py
python3 scripts/bench_analyze_jobs.py
```

### Command startup and ELF information for one file

`inspect` and `analyze` prepare only the selected command’s options.
GNU readelf retrieves the section table and build ID in one call.
`inspect` also uses that table for debug link and section checks.
If the table end is unrecognized it queries the information separately.

We measured two series on Namespace with Ubuntu 24.04 x86-64 and 2 virtual CPUs.
The values below show median elapsed time in milliseconds
from Python process startup to command exit.

| Command | Before (1) | After (1) | Before (2) | After (2) |
| --- | ---: | ---: | ---: | ---: |
| `inspect /usr/bin/true` | 40.7 | 24.6 | 43.4 | 26.2 |
| `analyze /usr/bin/true` | 49.6 | 37.2 | 43.9 | 34.5 |
| `analyze /usr/bin/python3` | 422.6 | 404.1 | 439.2 | 421.2 |

After one warm-up round per series we alternated old and new versions
for 20 rounds on `true` and 6 on Python. Terminal output and any JSON
report matched in all rounds. For large files instruction decoding remains
costly, reducing the startup gain’s effect on total time.
To repeat the comparison that produced the [raw data](../benchmarks/static-cli.json)
with the same native helpers, run these commands at the repository root.

```sh
(
  set -eu
  python3 scripts/native.py
  old=$(mktemp -d)
  trap 'rm -rf "$old"' EXIT
  git archive 8dc4a09 tavu.py tavu_core | tar xf - -C "$old"
  ln -s "$PWD/dist" "$old/dist"
  python3 scripts/bench_static_cli.py "$old/tavu.py"
)
```

### Decoding one ELF file with two jobs

`./tavu analyze --jobs 2 /usr/bin/python3` tries to use two GNU objdump
processes if the native scanner is available and the x86-64 ELF file’s
`.text` section is between 512 KiB and 16 MiB. The default is one job.
Even higher job counts start at most two decoding processes for a single file.
With multiple files Tavu distributes jobs across files.

Tavu selects a function in the middle third of the section. If both parts
have the same label and first instruction at the same address, the native
scanner reads them in order. It retains call history from the first part
without copying the second. If boundary verification fails or an older scanner
lacks second-file support it falls back to normal scanning. On Linux, if `.text`
is at most 4 MiB and the system supports it, each process writes to its own anonymous memory file.
The total cap remains 64 MiB. If either part reaches the 32 MiB
limit, Tavu discards the result and rescans in one pass. Larger sections
or missing Python system calls lead to use of two temporary files.
Choose `--jobs 1` if resources are limited.

On Namespace Ubuntu 24.04 x86-64 with 2 virtual CPUs we measured six rounds
per file in alternating order after one warm-up round.
Median times include command startup and writing the JSON report.

| File | 1 job | 2 jobs | Time reduction |
| --- | ---: | ---: | ---: |
| `/usr/bin/python3` | 446.9 ms | 261.9 ms | 41% |
| `/usr/bin/bash` | 165.0 ms | 109.4 ms | 34% |

Disassembly text, console output and JSON reports matched exactly for
both files. Local Linux timings varied more and median times fell
19% and 6% respectively. Repeat the comparison behind the [raw measurements](../benchmarks/objdump-ranges.json)
at the repository root.

```sh
python3 scripts/native.py
python3 scripts/bench_analyze_jobs.py /usr/bin/python3
python3 scripts/bench_analyze_jobs.py /usr/bin/bash
```

### Temporary write cost in parallel decoding

On Namespace Ubuntu 24.04 x86-64 with 2 virtual CPUs we compared `957a640`
and the memory file version with the same native helper.
Both used `analyze --jobs 2`. We ran each command three times without
writing reports and read the file system output counter (`ru_oublock`)
via `os.wait4`. The counter, previously 84,992 for Python and 27,792 for Bash
on every repetition, was zero in the new version. This measurement shows
neither total system memory use nor writes to swap.

In two separate series after one warm-up round each we generated JSON
reports eight times per series in alternating order. Console and report outputs matched every round.
We also compared the joined texts with single-pass objdump output.

| Input | Series 1 before / after (ms) | Series 2 before / after (ms) |
| --- | ---: | ---: |
| `/usr/bin/python3` | 258.1 / 246.2 | 262.8 / 265.2 |
| `/usr/bin/bash` | 128.3 / 123.0 | 127.0 / 129.7 |

In the [raw measurements](../benchmarks/objdump-buffer.json) time gains did not
recur across both series. The measured benefit was fewer temporary file writes.

### Reading two parts directly

The native scanner reads both files in 64 KiB blocks. Python sets the starting
offset in the second file to skip the header and overlapping instructions.
Single-pass scanning still reads line by line.

On Namespace Ubuntu 24.04 x86-64 with 2 virtual CPUs we compared `f29543d`
and the new version using their own native helpers. After one warm-up round
we measured eight rounds in alternating version order.
Console output and JSON reports matched byte for byte every round.

| Two jobs, median time | Series 1 before / after | Series 2 before / after |
| --- | ---: | ---: |
| `/usr/bin/python3` | 240.7 / 223.3 ms | 259.5 / 228.9 ms |
| `/usr/bin/bash` | 105.7 / 102.9 ms | 115.8 / 108.0 ms |

With one job Python time rose 2.6% and 0.3% in the two series. Bash time
changed less than 1% in either direction. We separately measured the temporary
file path with a synthetic 5,200,001-byte `.text` section. In three repetitions
without writing reports the file system output counter (`ru_oublock`) fell
from 48,264 to 32,008. The [raw measurements and synthetic input source](../benchmarks/scan-pair.json)
are kept separate from measurements on the two real inputs.

```sh
(
  set -eu
  old=$(mktemp -d)
  trap 'rm -rf "$old"' EXIT
  git archive f29543d tavu.py tavu_core native scripts/native.py | tar xf - -C "$old"
  (cd "$old" && python3 scripts/native.py)
  python3 scripts/native.py
  python3 scripts/bench_static_cli.py "$old/tavu.py" --jobs 1
  python3 scripts/bench_static_cli.py "$old/tavu.py" --jobs 2
)
```
