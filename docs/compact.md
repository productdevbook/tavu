# Shrinking compiled Linux programs

`compact` creates a distribution copy of an ELF program by stripping static symbols and debug information. It does not execute the target. It preserves the original file. Keeping both copies requires extra disk space.

```bash
./tavu compact ./program -o ./program-small
./tavu compare ./program ./program-small --arg data.txt --tree-ms 10
```

The second command runs both programs. Use it only with trusted programs. Choose an input suited to your program. Check location-dependent resources and plugins separately.

## Protection limits

This requires 64-bit little-endian Linux x86-64 or ARM64 ELF and `readelf`. If the section table ends the file, Tavu creates a temporary copy with a target-compatible `strip --strip-all`. It handles the Go files described below internally. In the ELF header only the section table location, section count and section name table index may change. Tavu compares the program header table and remaining segment bytes. It publishes the copy as a new file only if smaller. It never overwrites an existing destination.

Programs whose section table is elsewhere qualify only if the supported Go layout is verified. Tavu skips files with appended archives and programs with setuid, setgid or file capabilities. Expect no further gain from an already stripped file.

This check does not prove equivalence of all behavior. Programs reading their own files, checking file signatures or using static symbols may be affected. Keep the original file for debugging, profiling and BOLT. A smaller file alone does not ensure lower RAM or CPU use.

## Node.js and Bun experiment

To reduce memory sharing with the installed runtime on the same machine we ran original and compact runtimes from separate files. We used processors 0–3. Each version ran seven times with varying order for [three inputs](../example/runtime-cases.json). We compared standard output and error streams. Elapsed and CPU times are in milliseconds. Peak process tree PSS sampled every 10 ms is in MiB. The table shows medians.

| Program | Original bytes | Compact bytes | Savings |
|---|---:|---:|---:|
| Node.js v24.22.1 | 126,879,696 | 108,704,560 | 14.325% |
| Bun 1.5.0 | 159,201,928 | 159,153,848 | 0.030% |

Chrome’s 276,421,848-byte executable had no sections to strip. Tavu produced no copy for this file.

| Runtime | Input | Time (ms) | CPU (ms) | Peak PSS (MiB) |
|---|---|---:|---:|---:|
| Node.js | 250 thousand records | 390.53 → 362.63 | 256.59 → 255.49 | 55.67 → 56.15 |
| Node.js | 850 thousand records | 966.41 → 1,086.23 | 691.96 → 705.39 | 64.00 → 64.17 |
| Node.js | 12 thousand rows | 679.14 → 761.89 | 439.56 → 438.31 | 92.12 → 92.73 |
| Bun | 250 thousand records | 155.63 → 169.01 | 130.05 → 133.34 | 38.16 → 37.81 |
| Bun | 850 thousand records | 471.76 → 428.17 | 335.67 → 331.96 | 44.35 → 43.67 |
| Bun | 12 thousand rows | 431.55 → 415.85 | 309.34 → 312.67 | 60.22 → 59.99 |

Each cell shows original → compact. Measurements for [Node.js](../benchmarks/compact-node.json) and [Bun](../benchmarks/compact-bun.json) did not confirm consistent speed and memory gains across all inputs. Tavu recommended the original command for performance in both comparisons.

To repeat the experiment run `taskset -c 0-3 scripts/bench_compact.sh new-trial` from the repository root. Adjust the processor list for your machine. The script uses installed Node.js and Bun versions, saves measurement reports and removes temporary copies.

## Go toolchain

For files where the Go linker places the section table immediately after program headers, Tavu removes trailing `.debug_*`, `.symtab` and `.strtab` sections. `.shstrtab` must end exactly at the end of the file. Loaded sections retain their order and position. The old section table bytes near the start stay in the first load segment. The ELF header points to a new table written at the end. Unknown sections, overlaps or appended data disable this path. Shrinking requires neither source files nor a Go installation.

[Linux x86-64 measurements](../benchmarks/go-compact.json) with Go 1.27.1 produced the following results. The toolchain total covers go, gofmt, asm, cgo, compile, cover, fix, link, preprofile and vet. It includes the first three tools in the table.

| File | Original bytes | Compact bytes | Savings |
|---|---:|---:|---:|
| go | 17,142,188 | 15,877,296 | 7.38% |
| gofmt | 3,144,728 | 2,917,552 | 7.22% |
| compile | 28,238,898 | 26,195,120 | 7.24% |
| 10 tools in total | 92,651,820 | 86,200,032 | 6.96% |
| HTTP load client | 9,861,721 | 6,694,184 | 32.12% |

We compiled `scripts/api_load.go` separately with two empty Go caches. The second build used compact go and, via `-toolexec`, compact asm, compile and link. We recorded 89, 199 and 2 calls respectively. The two final executables matched exactly with `cmp`. Formatting go/types with gofmt also yielded matching output. We checked the load segments of the remaining tools without testing every function of each.

We also shrank the compiled HTTP client itself. With both clients we verified a total of 64,000 product requests on Node.js and Bun plus 32 boundary cases. These tests measure file size and output correctness. They support no conclusions on elapsed time, CPU or RAM.

To repeat, use a Go installation, Node.js, Bun and a fresh working directory. The second command runs local test servers and the clients created in the first step. Supply only an experiment directory you created yourself.

```bash
scripts/bench_go_compact.sh new-go-trial
python3 scripts/check_go_compact.py new-go-trial
```

### ARM64 check

Rebuilding gofmt with Go 1.27.1 for Linux ARM64 and shrinking it reduced its size from 4,190,162 to 2,819,368 bytes (32.72%). Under QEMU both copies produced identical 1,071,084-byte outputs matching the x86-64 executable’s output. This is emulator verification. Build options and debug contents differ from the installed x86-64 tool, so percentages are not directly comparable.

```bash
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -trimpath -o fmt-arm64 cmd/gofmt
./tavu compact fmt-arm64 -o fmt-arm64-small
qemu-aarch64-static fmt-arm64 "$(go env GOROOT)/src/go/types" > before.txt
qemu-aarch64-static fmt-arm64-small "$(go env GOROOT)/src/go/types" > after.txt
cmp before.txt after.txt
```
