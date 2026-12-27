# Tavu experiments

We took these measurements on Ubuntu 24.04 x86-64, AMD Ryzen 5 3600, Python 3.12.3, Node.js 24.22.1 and OpenJDK 21. Browser versions appear in the respective reports. The machine also handled other work. Some experiments overlapped. Each group measured its original within the same experiment. Do not read significance into small differences between experiments.

[Open the offline report](results.html). It shows why each option passed or failed. Each example provides evidence only for the inputs run. Test groups do not represent the population of programs. To rebuild the report from raw JSON in the source archive, run `python3 scripts/summary.py` at the repository root. This refreshes only the derived HTML and tab summary files. Use fresh output directories in the examples below for new measurements.

## Browser

```bash
./scripts/bench_chromium.sh /path/chrome series
./tavu optimize -o installed --runs 9 --tabs 24 --sites 3 --settle 14 -- google-chrome
./tavu optimize -o hundred --runs 5 --tabs 100 --sites 4 --settle 5 -- google-chrome
```

Each trial starts a headless browser with a fresh profile. Local pages create an 8 MiB array and 300 paragraphs. Different .test domains resolve to the local server. We verify the tab title each page generates. This experiment does not measure real internet latency, video playback, scrolling smoothness or tab switching time.

With Chrome for Testing 156 we measured each option nine times for 24 tabs and 3 sites, 24 tabs and 24 sites, and 48 tabs and 4 sites. We read memory 18 seconds after checking titles. The first and last groups selected a target of six renderer processes. With 24 distinct sites a ten-process target lowered both metrics in five of nine runs. Tavu required six successes and kept the original setting. The process limit does not override browser site isolation decisions. The desktop launcher omits test-specific automation flags.

On installed Chrome 149 with 24 tabs and 3 sites, a six-process target lowered time and memory together in four of nine paired runs. Tavu selected the original. With 100 tabs and 4 sites the same target won all five runs. In this second group median load time fell from 2.247 to 1.629 seconds, CPU time from 9.48 to 5.45 seconds and total anonymous RSS from 3,380 to 1,326 MiB. The results apply to different workloads. Wait times were 14 and 5 seconds respectively.

The browser experiment sums each process’s RssAnon from /proc. Do not interpret this as a peak or a change in system-wide physical memory. Browser protections prevented reading PSS for every process. CPU measurements derive from CPU times of processes accessible at that moment. They include startup, page loading and waiting. Wait times differ across groups.

### Extension experiment

```bash
python3 scripts/bench_tabs.py --chrome /path/chrome --out tabs.jsonl
```

We used Chrome for Testing with extension loading support. Two browsers ran side by side, one with the rule off and the other with it on. Order changed in the second experiment. The extension test copy had pre-granted permission only for the local server. Both experiments had three 400-second stages with 12, 24 and 36 background tabs. Each page accesses a 12 MiB array. The test extension targeted six tabs with a one-minute wait.

`benchmarks/tabs.jsonl` records a sample every 20 seconds. The summary uses the median of each stage’s final six samples. Both experiments discarded 30 of 36 tabs. The form page was protected and one tab reloaded. In all six stages the RssAnon difference stayed below 1%. This measurement cannot establish meaningful extension memory savings. This result is independent of the process target experiment.

## Installed tools

```bash
./tavu optimize -o javap --runs 9 --cases example/javap-cases.json --verify-cases example/javap-verify.json -- java -m jdk.jdeps/com.sun.tools.javap.Main -c
./tavu optimize -o batch --runs 9 --cases example/javap-batch.json --verify-cases example/javap-verify.json -- java -m jdk.jdeps/com.sun.tools.javap.Main -c
python3 scripts/bench_linux.py linux-trial --joint --runs 9 --lines 1200000 --cpu 8
```

For javap, which inspects Java classes, options for short JVM jobs won both experiments. Long-lived servers may see different results with the same settings. In-memory executable code and garbage collection behavior can change over time. javap tests do not write to class files.

For Linux programs `--cpu 8` selects an available logical processor on this machine. Remove it if unavailable on yours. We tried two inputs each for gzip, sort, mawk, sed, zstd and bzip2 using 1.2 million lines with a fixed seed. All six tools selected the original. Output checks passed on different, smaller data after selection. Raw results are under `benchmarks/real/joint/`. `real/start/` belongs to the earlier single-goal experiment.

## Compiled examples

```bash
gcc -O3 -fopenmp -Wl,--emit-relocs example/histogram.c -o histogram
taskset -c 0-5 ./tavu optimize -o color --runs 11 --cases example/histogram-cases.json --verify-cases example/histogram-verify.json -- ./histogram
javac -d classes example/Rows.java
jar --create --file rows.jar --main-class Rows -C classes .
./tavu optimize -o java-trial --runs 9 --cases example/jar-cases.json -- rows.jar
python3 scripts/check_arm64.py --count 128
```

In the OpenMP example each thread keeps its own color distribution. The test allowed six logical processors and selected three threads. This is a runtime setting change. Tavu applies it to the compiled application without reading source. In the ARM64 example 128 inputs matched under QEMU after LLVM BOLT rewriting. File size rose from 9,144 to 333,808 bytes. We did not measure speed on ARM hardware.

In the WebAssembly size experiment the module shrank from 556 to 316 bytes. In a separate execution experiment Tavu kept the original because the memory criterion failed. `benchmarks/counter.json` and `benchmarks/heap.json` are separate experiments targeting CPU and peak memory respectively. These results did not use the joint improvement criterion.

## Source scanning and Node.js

```bash
./tavu analyze node python3 java gzip sort mawk sed zstd bzip2 example/rows.cjs example/rows.py --report scan.json
./tavu profile --report profile.json -- example/rows.cjs 16000
./tavu optimize -o records --cases example/rows-cases.json --verify-cases example/verify.json -- example/rows.cjs
./tavu optimize -o service --probe example/probe.py --warmup-ms 150 --tree-ms 20 -- node example/server.cjs
```

The full scan inspected about 138 million instructions in 14 ELF files including two Chrome versions. Short backward branch regions showed copy calls in 11 files and allocation calls in 11 files. Missing symbols and inlined operations can escape detection. Instruction sequences alone cannot establish redundancy.

In the Node.js example deliberately copying an array at each step, about 71% of CPU samples were in collect and 20% in garbage collection. The rewrite removed copying on every iteration. `benchmarks/node-verified.json` is the final measurement. Four small verification inputs were separate from the two measured inputs. In the server example the client compared three responses with independently calculated values.

The program crashed in the first experiment rewriting the entire Node.js executable with BOLT. We excluded this file from distribution. The subsequent pass restricts rewriting to selected native Node functions when it detects Node.js symbols. The restricted copy passed 11 repetitions on three workloads but failed the joint gain criterion. `benchmarks/node-scoped.json` selected the original executable. The JS example gains come from changing the script. The Python array and sum examples also failed to meet both goals together.

## Package verification

We repeated the 100-tab, four-site experiment five times per option with single-file Tavu. The same six-process target won. Median load time fell from 4.26 to 2.90 seconds and CPU time from 10.45 to 5.94 seconds. Total anonymous RSS fell about 61%. Absolute times differ from the first series, so compare each group against its own original.

## Combining two changes in a compiled file

The example below compiles two separate C files into one Linux ELF program. Tavu receives only the compiled program. The experiment used processor 9. Choose an available processor on your machine or remove `taskset -c 9`.

```bash
gcc -O2 -Wl,--emit-relocs -DEXTERNAL_PIXEL example/heap.c example/pixel.c -o pixels
taskset -c 9 ./tavu optimize -o candidate --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 9 -- ./pixels
./candidate/run 320
```

In the first experiment none of six versions passed both goals together. The next experiment selected `inline32+trim` from ten versions. This candidate sets BOLT’s threshold for inlining small functions at call sites to 32 bytes and applies glibc memory settings in the launcher. With 192 chunks time fell from 239.2 to 199.2 ms and peak RSS from 74.0 to 38.7 MiB. With 320 chunks time fell from 409.2 to 343.8 ms and peak RSS from 122.5 to 63.7 MiB. We also verified inputs of 2, 17 and 100 chunks. Candidate lists differ between the two experiments in this synthetic example. For direct comparison use the second experiment’s own original.

A separate GNU sort experiment used 1.2 million lines and two sort orders. Unlike the earlier Linux scan it fixed neither processor nor thread count. Tavu found OMP_NUM_THREADS in the executable and tried different thread limits. In reverse order with four threads median peak RSS fell from 159.1 to 122.6 MiB while time rose from 399.5 to 413.0 ms. This experiment tried no combined candidates. Tavu kept the original.

## Multi-input ELF experiment with Tavu 0.5

On the same pixel program we collected separate BOLT counters for runs of 192 and 320 chunks. The combined profile showed 100,663,296 entries for `pixel_difference`. This matches (192 + 320) × 192 × 1,024. Inputs of 2, 17 and 100 chunks served only for behavior checks.

The nine-run comparison selected `profile+trim` from 12 versions. On the smaller input `inline32+trim` was faster. The following medians come from a single experiment.

| Chunks | Version | Time (ms) | CPU time (ms) | Peak RSS (MiB) |
|---:|---|---:|---:|---:|
| 192 | Original | 257 | 238 | 74.0 |
| 192 | inline32+trim | 200 | 191 | 38.7 |
| 192 | profile+trim | 213 | 191 | 38.7 |
| 320 | Original | 410 | 390 | 122.5 |
| 320 | inline32+trim | 344 | 321 | 63.7 |
| 320 | profile+trim | 319 | 311 | 63.7 |

Both candidates used the same memory setting. The total gain comes from applying machine code changes and memory settings together. We cannot infer that profiling alone would produce the same result. See the [pixel profile report](../benchmarks/pixels-profile.json) for raw values.

## Separate symbol file with Tavu 0.6

```bash
gcc -O2 -g -Wl,--emit-relocs -DEXTERNAL_PIXEL example/heap.c example/pixel.c -o original
objcopy --only-keep-debug original hidden.sym
strip -o pixels original
objcopy --add-gnu-debuglink=hidden.sym pixels
mkdir bare
cp pixels bare/pixels
./tavu inspect pixels
./tavu optimize -o recovered --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 7 -- ./pixels
./tavu optimize -o without --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 7 -- ./bare/pixels
```

Both groups used copies of the same file. Measurements partly overlapped on different logical processors (9 and 4 respectively). Compare each group’s candidates against its own original.

In the group without a symbol file BOLT changed 6 of 14 functions. Tavu selected the original. In the other group Tavu found the differently named hidden.sym file and verified Build ID and CRC32. The code relocation table was restored and `profile+trim` won. Peak RSS and time fell together.

| Input | Original time | Selected time | Original RSS | Selected RSS |
|---|---:|---:|---:|---:|
| 192 | 218.4 ms | 188.9 ms | 74.0 MiB | 38.7 MiB |
| 320 | 388.0 ms | 317.5 ms | 122.5 MiB | 63.7 MiB |

In this synthetic test the separate file came from the same build. Matching symbol files may be unavailable for real applications. A symbol file cannot supply relocation information never generated during the build.

Repeat the ARM64 test with `python3 scripts/check_arm64.py --stripped --count 128`. Under QEMU 128 outputs matched. File size rose from 5,288 to 333,712 bytes. This experiment does not measure speed.

### Function counts in six installed tools

We measured two inputs with five repetitions using `python3 scripts/bench_linux.py trial --joint --runs 5 --lines 150000 --cpu 8`. Each row shows counts from one BOLT pass. We did not recount the same functions across multiple candidates.

| Program | Detected | Rewritten | Selection |
|---|---:|---:|---|
| gzip | 146 | 68 | Original |
| sort | 237 | 113 | Original |
| mawk | 243 | 157 | Original |
| sed | 228 | 116 | Original |
| zstd | 715 | 596 | Original |
| bzip2 | 74 | 24 | Original |

Outputs matched on extra verification inputs for all six programs. The number of changed functions alone does not demonstrate a performance gain.

## Tavu 1.0

### Scanning cost

First we compared counters from two scanners on Node.js, installed Chrome, sort, zstd, grep, mawk, sed and bzip2. Results matched for 71,800,691 instructions. To reduce concurrency effects the second measurement below ran the versions individually in alternating order.

```bash
python3 scripts/native.py
python3 scripts/bench_scanner.py scan-times.json /usr/bin/python3 /usr/bin/{sort,zstd,grep,mawk,sed,bzip2}
```

[Medians of five measurements](../benchmarks/scanner.json) include Tavu’s own scanning cost and objdump time. Scanned programs were never executed. Python took 4.28 seconds elapsed and 4.26 seconds of CPU time. The C++ scanner took 2.20 seconds elapsed and 1.94 seconds of CPU time. Both measurements showed 21.75 MiB peak RSS. Static counters, named calls and possible loop counts all matched.

In the Linux package a C helper launches foreground jobs. It collects CPU time and peak RSS via wait4. Elapsed time runs from child process creation to completion of the wait. CPU time excludes time spent by the C helper. Avoid direct comparisons with very short runs in older versions for this reason. Browser and server experiments use separate measurement methods.

### File-producing command

```bash
./dist/tavu-linux optimize --output-file output.jar --cases example/archive-cases.json --verify-cases example/archive-verify.json --runs 9 -o archive -- java -m jdk.jartool/sun.tools.jar.Main --create --no-manifest --file '{output}'
./dist/tavu-linux verify archive
./archive/run trial.jar -C example rows.py
unzip -p trial.jar rows.py | cmp - example/rows.py
```

With OpenJDK 21 we compared archive contents byte for byte every run. When archiving example files, median time fell from 330.3 to 232.9 ms and peak RSS from 49.9 to 42.9 MiB. When archiving extension files time fell from 281.9 to 215.7 ms and peak RSS from 48.7 to 42.7 MiB. Both groups selected the same JVM settings. [Archive measurements](../benchmarks/archive.json) apply to this machine and the inputs at measurement time. Archive metadata may vary across machines.

### 100 tabs in the V1 package

With `./dist/tavu-linux optimize -o browser-v1 --tabs 100 --sites 4 --settle 5 --runs 5 -- google-chrome` we measured each option five times on installed Chrome 149. In [V1 browser measurements](../benchmarks/chromium/v1.json) the six-renderer target reduced both pre-wait time and total anonymous RSS in all paired runs. Median startup and load time fell from 2.603 to 1.976 seconds, CPU time from 9.85 to 5.65 seconds and total anonymous RSS from about 3,386 to 1,327 MiB. This headless test covers four local sites. Shared pages can be counted more than once, so do not interpret total anonymous RSS as physical memory consumption.
