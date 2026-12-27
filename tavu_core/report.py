"""Offline HTML reports. No remote content or client-side scripts."""

import json
import math
from html import escape
from pathlib import Path

from .goals import GOALS

CSS = """
:root{color-scheme:light;--text:#132d32;--muted:#476165;--line:#cbdcdb;--green:#00694e}
*{box-sizing:border-box}
body{margin:0;background:#f5f8f7;color:var(--text);font:15px/1.53 system-ui,sans-serif}
main{width:min(1040px,94%);margin:38px auto 68px}
header{margin-bottom:28px}
.brand{font-weight:760;letter-spacing:-.05em;font-size:26px;color:var(--green)}
h1{font-size:clamp(28px,5vw,40px);line-height:1.13;letter-spacing:-.035em;margin:28px 0 12px}
h2{font-size:21px;letter-spacing:-.02em;overflow-wrap:anywhere;margin:0}
h3{font-size:15px;margin:20px 0 8px}
p{margin:8px 0;max-width:80ch;color:var(--muted)}
section{padding:24px;margin-top:18px;border:1px solid var(--line);border-radius:14px;background:white}
.table{overflow-x:auto;margin:14px 0 6px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:14px}
th,td{text-align:right;padding:10px 12px;border-bottom:1px solid #e4edec}
th:first-child,td:first-child{text-align:left}
th{font-size:13px;font-weight:600;color:var(--muted)}
.pick{background:#e2f5ee;font-weight:630}
small{display:block;color:var(--muted);font-size:12px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:16px;margin:18px 0}
.tile{border-left:3px solid #5b998b;padding:4px 12px}
.tile b{display:block;font-size:23px;font-variant-numeric:tabular-nums}
.pos{color:var(--green)} .neg{color:#934318}
summary{cursor:pointer;color:var(--green);font-weight:600;padding:10px 0}
li{margin:6px 0;overflow-wrap:anywhere}
details{margin-top:16px}td details{margin:0}td summary{padding:0}nav{display:flex;flex-wrap:wrap;gap:6px 16px}
a{color:var(--green);text-underline-offset:3px;overflow-wrap:anywhere}
section{scroll-margin:20px}.back{display:inline-block;margin-top:18px;font-size:13px}
nav{padding:10px 0}.overview{background:#e8f4f0;border-radius:12px;padding:4px 16px}
.overview .tiles{grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}
@media(max-width:500px){.overview .tile{font-size:13px;padding:0 6px}.overview{padding:1px 6px}}
code{font-size:.92em;overflow-wrap:anywhere}
@media(max-width:600px){main{margin-top:16px}section{padding:14px}td,th{padding:8px}}
@media print{body{background:white}main{width:100%;margin:0}section{break-inside:avoid}
nav{display:none}table{font-size:11px}th,td{padding:5px}}
"""

NAMES = {
    "release": "Original",
    "source": "Source copy",
    "full-table": "Full-table cache",
    "v8-small": "V8 size optimization",
    "tier-one": "JVM · TieredStopAtLevel=1",
    "v8-serial": "V8 · Single-threaded garbage collection",
    "bun-gc": "Bun · Concurrent garbage collection disabled",
    "bun-smol": "Bun low-memory mode",
    "go-gc-150": "Go · GOGC=150",
    "go-gc-50": "Go · GOGC=50",
    "arenas": "Memory pools",
    "trim": "Return memory",
    "combined": "Combined settings",
    "mmap": "Memory mapping",
    "per-site": "Process per site",
    "workers6": "Process target 6",
    "workers10": "Process target 10",
    "client": "Short JVM job",
    "serial-gc": "Serial garbage collection",
    "candidate": "Candidate",
    "bolt": "BOLT",
    "inline": "Small functions",
    "inline32": "BOLT · 32-byte threshold",
    "profile": "Profile",
}
MEMORY = {"footprint_kib":"Physical footprint","tree_pss_kib": "Peak PSS", "peak_kib": "Peak RSS", "anon_rss_kib": "Total anonymous RSS"}


def name(key):
    if "+" in key:
        return " + ".join(name(part) for part in key.split("+"))
    if key.startswith("go-procs-") and key[9:].isdigit():
        return f"Go · GOMAXPROCS={int(key[9:])}"
    if key.startswith("omp-") and key[4:].isdigit():
        return f"OpenMP · {int(key[4:])} threads"
    return escape(NAMES.get(key, key))


def number(value):
    return f"{value:,.1f}"


def tile(label, value, note=""):
    return f'<div class="tile">{escape(label)}<b>{value}</b><small>{note}</small></div>'


def comparison(value, base):
    if not base:
        return "-"
    change = (value / base - 1) * 100
    if abs(change) < 0.05:
        return "Same"
    return (
        f'<span class="{"pos" if change < 0 else "neg"}">'
        f"{'−' if change < 0 else '+'}{number(abs(change))}%</span>"
    )


def table(headers, rows, highlight=None):
    text = '<div class="table"><table><thead><tr>'
    text += "".join(f"<th>{escape(title)}</th>" for title in headers)
    text += "</tr></thead><tbody>"
    for i, row in enumerate(rows):
        text += '<tr class="pick">' if i == highlight else "<tr>"
        text += "".join(f"<td>{value}</td>" for value in row) + "</tr>"
    return text + "</tbody></table></div>"


def show_portable(files):
    def count(value):
        return "-" if value is None else f"{int(value):,}"

    def code_size(image):
        total = count(image["code_section_bytes"])
        sections = image.get("code_sections")
        if not sections:
            return total
        rows = [
            [escape(section["name"]), count(section["file_bytes"])]
            for section in sorted(sections, key=lambda item: int(item["file_bytes"]), reverse=True)
        ]
        return (
            f"<details><summary>{total}</summary>" + table(["Section", "Bytes"], rows) + "</details>"
        )

    rows = []
    for entry in files:
        kind = entry["format"]
        if kind not in ("Mach-O", "PE32+"):
            continue
        for image in entry["images"]:
            rows.append(
                [
                    escape(entry["name"]),
                    kind,
                    escape(image["arch"]),
                    code_size(image),
                    count(image.get("symbol_records", image.get("coff_symbol_records"))),
                    count(image.get("function_starts_records")),
                    count(image.get("exception_directory_records")),
                ]
            )
    if not rows:
        return ""
    return (
        "<h3>Mach-O and PE32+ headers</h3>"
        "<p>Each row represents one architecture. Function starts apply to Mach-O and "
        "exception records to PE32+. A dash indicates no valid number. "
        "These records do not show total function count or execution time.</p>"
        + table(
            [
                "Program",
                "Format",
                "Architecture",
                "Code (bytes)",
                "Symbol records",
                "Function starts",
                "Exception records",
            ],
            rows,
        )
    )


def show_analysis(report):
    files = [entry for entry in report["files"] if entry["format"] == "ELF"]
    counts = report["files_with_possible_loop_calls"]
    total = sum(entry["static_counts"]["instructions"] for entry in files)
    text = '<div class="tiles">'
    text += tile("ELF files", str(len(files)))
    text += tile("Machine instructions", f"{total:,}")
    text += tile("Copies", str(int(counts.get("copy", 0))), "Files")
    text += tile("Memory allocation", str(int(counts.get("allocate", 0))), "Files")
    text += "</div><p>The last two columns count regions with calls to identifiable functions in branches that jump back up to 512 bytes. Counts do not establish execution frequency or prove a defect.</p>"
    rows = []
    for entry in files:
        count = entry["static_counts"]
        sites = entry["short_backward_edges_with_calls"]
        rows.append(
            [
                escape(entry["name"]),
                escape(entry["arch"]),
                "-"
                if entry.get("text_bytes") is None
                else f"{int(entry['text_bytes']):,}",
                f"{count['instructions']:,}",
                f'{int(sites.get("copy", 0)):,}',
                f'{int(sites.get("allocate", 0)):,}',
            ]
        )
    if files:
        text += table(["Program", "Architecture", ".text (bytes)", "Instructions", "Copies", "Allocation"], rows)
    else:
        text = ""
    text += show_portable(report["files"])
    scripts = []
    for entry in report["files"]:
        if "source" not in entry:
            continue
        detail = entry["source"]
        lines = ", ".join(str(int(n)) for n in detail.get("lines", []))
        rules = detail.get("rules", [detail.get("rule", "")])
        labels = {
            "array-spread-to-push": "Copying the entire array",
            "array-concat-to-push": "Concatenating arrays at every step",
            "list-copy-to-append": "Copying the entire list",
            "copy-sum": "Summing directly without copying the array",
            "owned-json": "Redundant JSON copy of a local record array",
            "static-table-json": "Bounded JSON cache for a fixed numeric table",
            "sum-range": "Summing range values without an intermediate copy",
            "stream-sum": "Summing an intermediate list",
        }
        note = ", ".join(escape(labels.get(key, key)) for key in rules)
        if detail.get("strategy") == "stride":
            note += " · Generate rows only for the requested group"
        scripts.append(
            [
                escape(entry["name"]),
                lines or "-",
                note or ("Skipped" if detail.get("skip") else "No match"),
            ]
        )
    if scripts:
        text += "<h3>Source code candidates</h3>" + table(["Script", "Line", "Operation"], scripts)
    if report.get("errors"):
        text += f'<p class="neg">{len(report["errors"])} files could not be analyzed.</p>'
    return text


def missed_gain(metric, ratio):
    gain = 100 * (1 - ratio)
    if gain < 0:
        return f"{metric} use increased" if metric == "memory" else "time increased"
    if gain == 0:
        return f"{metric} was unchanged"
    # Never round a rejected candidate up to the 3% threshold.
    shown = f"{gain:.3f}"
    if shown == "3.000":
        return f"{metric} gain below 3%"
    if shown == "0.000":
        return f"{metric} gain below 0.001%"
    return f"{metric} gain {shown}% (at least 3% required)"


def decision(report, index, memory):
    evidence = report.get("comparison")
    if not evidence or not report.get("runs"):
        return ""
    goal = report.get("goal", "both")
    policy = GOALS[goal]
    runs = int(report["runs"])
    required = math.ceil(runs * 2 / 3)
    items = []
    for key, results in evidence.items():
        check = results[index]
        reasons = []
        ratios = check.get("ratios", {})
        if not ratios:
            reasons.append("original measurement was zero, ratio unavailable")
        else:
            if ratios["seconds"] > policy.time_limit:
                reasons.append(
                    "time increased by more than 5%"
                    if goal == "memory"
                    else missed_gain("time", ratios["seconds"])
                )
            if ratios[memory] > policy.memory_limit:
                reasons.append(
                    "memory increased by more than 5%"
                    if goal == "speed"
                    else missed_gain("memory", ratios[memory])
                )
            if ratios["cpu_seconds"] > policy.cpu_limit:
                reasons.append(
                    "CPU time increased by more than 5%" if goal == "memory" else "CPU time increased"
                )
            if ratios.get("switch_seconds", 1) > 1:
                reasons.append("returning to the tab took longer")
            for latency in ("p95_us", "p99_us"):
                if ratios.get(latency, 1) > 1:
                    reasons.append(f"{latency[:3]} latency increased")
            for latency, wins_latency in check.get("latency_paired_wins", {}).items():
                wins_latency = int(wins_latency)
                if wins_latency < required:
                    reasons.append(
                        f"{latency[:3]} paired runs {wins_latency}/{runs}, at least {required} required"
                    )
            wins = int(check["paired_wins"])
            if wins < required:
                label = {
                    "both": "joint gain in paired runs",
                    "speed": "time gain in paired runs",
                    "memory": "memory gain in paired runs",
                }[goal]
                reasons.append(f"{label} {wins}/{runs}, at least {required} required")
        result = ", ".join(reasons) or f"criteria met ({wins}/{runs})"
        items.append(f"<li><strong>{name(key)}</strong> · {result}</li>")
    return "<details><summary>Selection criteria</summary><ul>" + "".join(items) + "</ul></details>"


def elf_summary(info):
    if not info:
        return ""
    descriptions = {
        "embedded": "Symbols are in the program.",
        "external": "Verified the separate symbol file and merged it into a temporary copy.",
        "stripped": "No symbol table. Function boundaries may be incomplete.",
    }
    text = descriptions.get(info.get("symbols"), "")
    if info.get("debug_crc_checked"):
        text += " Build ID and CRC32 matched."
    if info.get("relocations"):
        text += " Code relocation table available."
    result = f"<p>{text}</p>"
    if info.get("rewrites"):
        rows = [
            [name(key), f'{int(value["changed"]):,}', f'{int(value["total"]):,}']
            for key, value in info["rewrites"].items()
        ]
        result += table(["BOLT candidate", "Changed functions", "Detected functions"], rows)
    return result


def native_profile(info):
    text = f"<h3>ELF runtime profile · Inputs {int(info['inputs'])}</h3>"
    rows = [
        [escape(entry["function"]), f"{int(entry['entries']):,}"]
        for entry in info["hot_entries"]
    ]
    if not rows:
        return text + "<p>No named entry records between functions found.</p>"
    text += "<p>BOLT counters count transitions from another function to the entry point. This count does not measure CPU time spent in the function.</p>"
    return text + table(["Target function", "Entries"], rows)


def sustained_section(result, runs, goal="both"):
    candidate = result["candidate"]
    text = f"<h3>Sustained load check · {name(candidate)}</h3>"
    if "failed" in result:
        return text + f'<p class="neg">{name(result["failed"])} · {escape(result["reason"])}</p>'
    text += f"<p>Each run lasted {int(result['duration'])} seconds. Time and CPU cost are per successful request. PSS is the peak for the server process tree.</p>"
    for index, case in enumerate(result["medians"]):
        rows = []
        for key in ("release", candidate):
            row = case[key]
            rows.append(
                [
                    name(key),
                    number(1 / row["seconds"]),
                    number(row["cpu_seconds"] * 1e6),
                    number(row["tree_pss_kib"] / 1024),
                ]
            )
        headings = [f"Input {index + 1}", "Requests/s", "CPU (µs/request)", "PSS (MiB)"]
        if "p95_us" in case["release"]:
            headings.extend(["p95 (µs)", "p99 (µs)"])
            for values, key in zip(rows, ("release", candidate), strict=True):
                values.extend([number(case[key]["p95_us"]), number(case[key]["p99_us"])])
        text += table(headings, rows)
        text += decision(dict(result, runs=runs, goal=goal), index, "tree_pss_kib")
    return text


def show_performance(report):
    selected = report.get("recommended", report.get("winner"))
    cases = report["medians"]
    if isinstance(cases, dict):
        cases = [cases]
    memory = report.get("memory", "peak_kib")
    unit = MEMORY[memory]
    if not selected or not cases:
        raise ValueError("Missing comparison result")
    label = (
        "Kept the original."
        if selected == "release"
        else f"Selected version <strong>{name(selected)}</strong>."
    )
    goal = report.get("goal", "both")
    text = f"<p>{label} Input groups · {len(cases)}."
    if report.get("goal") in GOALS:
        text += f" Goal · {GOALS[goal].label} ({escape(goal)})."
    if report.get("runs"):
        text += f" Runs per version · {int(report['runs'])}."
    text += "</p>"
    extra = (
        report.get("verification", {}).get("extra_cases")
        if isinstance(report.get("verification"), dict)
        else 0
    )
    if extra:
        text += f"<p>The selected version passed output checks on {int(extra)} additional inputs. These inputs did not affect timing.</p>"
    text += elf_summary(report.get("analysis", {}).get("elf"))
    if report.get("analysis", {}).get("profile"):
        text += native_profile(report["analysis"]["profile"])
    if report.get("analysis", {}).get("combinations"):
        text += "<p>Combined candidates test multiple settings or a setting with a code change. Selection used measurements separate from the pilot.</p>"
    warning = report.get("analysis", {}).get("warning")
    if warning:
        text += f'<p class="neg">{escape(warning)}</p>'
    if "confirmation" in report:
        attempts = [*report.get("confirm_policy", {}).get("prior", []), report["confirmation"]]
        for position, confirm in enumerate(attempts, 1):
            text += f"<h3>Confirmation · {position}/{len(attempts)} · Runs {int(confirm['runs'])}</h3>"
            for i, rows in enumerate(confirm["medians"]):
                text += table(
                    [f"Input {i + 1}", "Time (ms)", "CPU (ms)", unit],
                    [
                        [
                            name(k),
                            number(v["seconds"] * 1000),
                            number(v["cpu_seconds"] * 1000),
                            number(v[memory] / 1024),
                        ]
                        for k, v in rows.items()
                    ],
                )
                text += decision(dict(confirm, goal=goal), i, memory)
        text += "<h3>Initial selection</h3>"
    if "sustained" in report:
        for attempt in report.get("sustain_policy", {}).get("prior", []):
            text += sustained_section(attempt, report["runs"], goal)
        text += sustained_section(report["sustained"], report["runs"], goal)
        text += "<h3>Initial selection · fixed workload</h3>"
    if "tabs" in report:
        text += (
            f"<p>{escape(report.get('version', 'Chromium'))} · {int(report['tabs'])} tabs, {int(report['sites'])} local sites. "
            f"Wait after loading {int(report.get('settle_seconds', 0))} seconds. "
            "Time includes browser startup and page loading. "
            + ("macOS physical footprint is summed across the browser tree.</p>" if memory == "footprint_kib" else "Total RssAnon may count some shared pages more than once.</p>")
        )
    if report.get("workload") == "file":
        text += "<p>Each run produced a fresh file. The comparison used digests of file contents, standard output and standard error.</p>"
    if report.get("workload") == "service":
        text += "<p>Time covers the client workload. CPU and sampled PSS refer to the server.</p>"
    for i, stats in enumerate(cases, 1):
        base, pick = stats["release"], stats[selected]
        if len(cases) > 1:
            text += f"<h3>Input {i}</h3>"
        if selected != "release":
            text += '<div class="tiles">'
            for key, title, scale, suffix in (
                ("seconds", "Time", 1000, "ms"),
                ("cpu_seconds", "CPU time", 1000, "ms"),
                (memory, unit, 1 / 1024, "MiB"),
            ):
                text += tile(
                    title,
                    comparison(pick[key], base[key]),
                    f"{number(base[key] * scale)} → {number(pick[key] * scale)} {suffix}",
                )
            text += "</div>"
        rows = []
        for key, values in stats.items():
            rows.append(
                [
                    name(key),
                    number(values["seconds"] * 1000),
                    comparison(values["seconds"], base["seconds"]),
                    number(values["cpu_seconds"] * 1000),
                    number(values[memory] / 1024),
                    comparison(values[memory], base[memory]),
                ]
            )
        text += table(
            ["Version", "Time (ms)", "Difference", "CPU (ms)", unit + " (MiB)", "Difference"],
            rows,
            list(stats).index(selected),
        )
        if report.get("switch_check") == "two-frames":
            text += "<p>Startup ends at the first browser response. Tab return time runs from activation to the second animation frame. CPU and memory sampling ends before switching tabs.</p>"
            text += table(
                ["Version", "Startup (ms)", "Tab return (ms)", "Processes"],
                [
                    [
                        name(key),
                        number(row["startup_seconds"] * 1000),
                        number(row["switch_seconds"] * 1000),
                        number(row["processes"]),
                    ]
                    for key, row in stats.items()
                ],
                list(stats).index(selected),
            )
        text += decision(report, i - 1, memory)
    if report.get("rejected"):
        text += (
            "<p>Failed to complete the test · " + ", ".join(name(k) for k in report["rejected"]) + ".</p>"
        )
    return text


def show_profile(report):
    measured = report["measured"]
    text = "<p>Single run. Function distribution comes from a separate profiling run.</p>"
    text += '<div class="tiles">'
    for key, title, scale, unit in (
        ("seconds", "Time", 1000, "ms"),
        ("cpu_seconds", "CPU time", 1000, "ms"),
        ("peak_kib", "Peak RSS", 1 / 1024, "MiB"),
    ):
        text += tile(title, number(measured[key] * scale) + " " + unit)
    text += "</div>"
    text += elf_summary(report.get("elf"))
    if report.get("native_profile"):
        text += native_profile(report["native_profile"])
    if report.get("profile_error"):
        text += '<p class="neg">' + escape(report["profile_error"]) + "</p>"
    if report.get("hotspots"):
        sampled = report.get("runtime") in ("node", "bun")
        labels = ["Samples", "Sample share (%)"] if sampled else ["Calls", "Self time (ms)"]
        rows = []
        for fn in report["hotspots"]:
            where = escape(fn["file"]) + " · " + str(int(fn["line"])) if fn["line"] else "-"
            count = fn["samples" if sampled else "calls"]
            cost = fn["sample_percent" if sampled else "self_ms"]
            rows.append([escape(fn["function"]), where, f'{int(count):,}', number(cost)])
        text += table(["Function", "File and line", *labels], rows)
    return text


def show_tabs(report):
    text = "<p>Median total anonymous RSS over the final 120 seconds of each stage. The comparison used two separate browsers displaying the same pages. Pages of memory may be counted more than once.</p>"
    rows = []
    for sample in report["tab_stages"]:
        base = sample["baseline_kib"]
        test = sample["extension_kib"]
        rows.append(
            [str(int(sample[key])) for key in ("trial", "tabs", "discarded")]
            + [number(base / 1024), number(test / 1024), comparison(test, base)]
        )
    text += table(["Trial", "Tabs", "Discarded", "Original (MiB)", "Extension (MiB)", "Difference"], rows)
    if report["checks_passed"]:
        text += "<p>At the end of the trials the form data was intact and the selected discarded tab reloaded.</p>"
    return text


def scanner_section(report):
    count = sum(int(item["instructions"]) for item in report["inputs"])
    text = f"<p>{len(report['inputs'])} programs, {count:,} machine instructions. Versions alternated for {int(report['runs'])} runs each. Measurements include objdump time.</p>"
    if report["identical"]:
        text += "<p>All analysis counters matched across both scanners.</p>"
    rows = []
    for key, label in (("python", "Python"), ("native", "C++")):
        values = report["medians"][key]
        rows.append(
            [
                label,
                number(1000 * values["seconds"]),
                number(1000 * values["cpu_seconds"]),
                number(values["peak_kib"] / 1024),
            ]
        )
    return text + table(["Scanner", "Time (ms)", "CPU (ms)", "Peak RSS (MiB)"], rows)


def section_body(report):
    if "identical" in report and "inputs" in report:
        return scanner_section(report)
    if "files" in report:
        return show_analysis(report)
    if "measured" in report:
        return show_profile(report)
    if "tab_stages" in report:
        return show_tabs(report)
    return show_performance(report)


def _binary_sizes(report):
    if not isinstance(report.get("files"), list) or report.get("errors"):
        raise ValueError("Size comparison requires error-free analysis reports")
    sizes = {}

    def add(key, value):
        if key in sizes:
            raise ValueError(f"Multiple matches · {key[0]} ({key[1]})")
        if type(value) is not int or value < 0:
            raise ValueError("Byte count must be a nonnegative integer")
        sizes[key] = value

    for entry in report["files"]:
        kind = entry["format"]
        if kind not in ("ELF", "Mach-O", "PE32+"):
            continue
        name = entry["name"]
        add((name, kind, None), entry["bytes"])
        if kind == "ELF":
            if entry.get("text_bytes") is not None:
                add((name, kind, entry["arch"]), entry["text_bytes"])
        else:
            for image in entry["images"]:
                add((name, kind, image["arch"]), image["code_section_bytes"])
    if not sizes:
        raise ValueError("No compiled program found in analysis report")
    return sizes


def size_diff(reports):
    if len(reports) != 2:
        raise ValueError("--size-diff requires two analysis reports, old then new")
    before, after = (_binary_sizes(data) for _, data in reports)
    rows = []
    for key in dict.fromkeys([*before, *after]):
        name, kind, arch = key
        old, new = before.get(key), after.get(key)
        if kind == "ELF" and arch is not None and (old is None or new is None):
            # Legacy reports have no .text measurement. Avoid a false addition or removal.
            if (name, kind, None) in before and (name, kind, None) in after:
                continue
        if old is None:
            delta = "Added"
        elif new is None:
            delta = "Removed"
        else:
            delta = f"{new - old:+,}" if new != old else "0"
        scope = ".text" if kind == "ELF" else "Code"
        rows.append(
            [
                escape(name),
                kind,
                "File" if arch is None else scope + " · " + escape(arch),
                "-" if old is None else f"{old:,}",
                "-" if new is None else f"{new:,}",
                delta,
            ]
        )
    return (
        "<section><h2>Size differences (bytes)</h2>"
        f"<p>Old report · {escape(reports[0][0])} · New report · {escape(reports[1][0])}</p>"
        "<p>File size includes code sections. Size differences do not indicate execution speed.</p>"
        + table(["Program", "Format", "Scope", "Old", "New", "Difference"], rows)
        + "</section>"
    )


def page(reports, *, compare_sizes=False):
    diff = size_diff(reports) if compare_sizes else ""
    sections = []
    links = []
    back = '<a class="back" href="#top">↑ Back to top</a>' if len(reports) > 3 else ""
    for i, (title, report) in enumerate(reports):
        section = section_body(report)
        sections.append(f'<section id="r{i}"><h2>{escape(title)}</h2>{section}{back}</section>')
        links.append(f'<a href="#r{i}">{escape(title)}</a>')
    menu = "<nav>" + "".join(links) + "</nav>" if len(links) > 1 else ""
    if len(links) > 5:
        decisions = [r["recommended"] for _, r in reports if "recommended" in r]
        menu = f"<details><summary>All sections ({len(links)})</summary>{menu}</details>"
        if decisions:
            original = decisions.count("release")
            totals = tile("Comparisons", str(len(decisions)))
            totals += tile("Selected a candidate", str(len(decisions) - original))
            totals += tile("Kept the original", str(original))
            menu = '<div class="overview"><div class="tiles">' + totals + "</div></div>" + menu
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Tavu · Measurements</title><style>{CSS}</style></head>
<body><main id="top"><header><div class="brand">Tavu</div><h1>Performance measurements</h1>
<p>Version comparisons show medians. Negative values indicate a decrease relative to the original.
Results depend on the machine and test inputs.</p></header>
{diff}{menu}{"".join(sections)}</main></body></html>"""


def write_report(destination, reports, *, compare_sizes=False):
    try:
        text = page(reports, compare_sizes=compare_sizes)
    except (AttributeError, IndexError, KeyError, TypeError, ArithmeticError) as error:
        raise ValueError("Expected a comparison, profile or analysis report") from error
    with destination.open("x", encoding="utf-8") as file:
        file.write(text)


def report_command(a):
    rows = [(path.stem, json.loads(path.read_text(encoding="utf-8"))) for path in a.inputs]
    write_report(a.output, rows, compare_sizes=a.size_diff)
    print(a.output.absolute())


def add_report(commands):
    p = commands.add_parser(
        "report", help="Generate offline HTML from analysis and comparison results"
    )
    p.add_argument("inputs", nargs="+", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument(
        "--size-diff",
        action="store_true",
        help="Compare file and code sizes across two analyses",
    )
    p.set_defaults(handler=report_command)
