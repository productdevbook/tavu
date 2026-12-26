"""Validate cases and compare candidates under an equal-weight regression policy."""

import json
import os
import statistics
import subprocess

from .measure import medians_of


def load_cases(a):
    if not a.cases:
        return [a.arg]
    if a.arg:
        raise ValueError("--arg ve --cases birlikte kullanılamaz")
    cases = json.loads(a.cases.read_text(encoding="utf-8"))
    if (
        not isinstance(cases, list)
        or not cases
        or not all(
            isinstance(case, list) and all(isinstance(arg, str) and "\0" not in arg for arg in case)
            for case in cases
        )
    ):
        raise ValueError("--cases dosyası boş olmayan bir argüman dizileri listesi olmalı")
    return cases


def choose_cases(medians, goal):
    # Equal weight for each workload. Enforce the regression limit separately.
    scores = {}
    for name in medians[0]:
        if name == "release":
            continue
        ratios = []
        for case in medians:
            base, row = case["release"], case[name]
            if base[goal] <= 0 or any(row[k] > 1.05 * base[k] for k in base):
                break
            ratios.append(row[goal] / base[goal])
        else:
            score = statistics.mean(ratios)
            if score <= 0.97:
                scores[name] = score
    return min(scores, key=scores.get, default="release")


def report_path(a, dest):
    report = a.report or dest.with_name(dest.name + ".json")
    if report.resolve() == dest.resolve() or report.exists() or report.is_symlink():
        raise ValueError(f"Rapor için farklı ve yeni bir dosya seçin — {report}")
    return report


def compare(a, paths, failures, refs, checked):
    errors = (OSError, ValueError, subprocess.CalledProcessError)
    samples = [{name: [] for name in paths} for _ in refs]
    for run in range(a.runs):
        for i, rows in enumerate(samples):
            order = list(paths)
            start = (run + i) % len(order)
            for name in order[start:] + order[:start]:
                try:
                    rows[name].append(checked(paths[name], i))
                except errors as error:
                    if name == "release":
                        raise
                    failures[name] = str(error)
                    del paths[name]
                    for case in samples:
                        del case[name]

    medians = [medians_of(rows) for rows in samples]
    winner = choose_cases(medians, a.goal)
    summary = dict(
        recommended=winner,
        goal=a.goal,
        medians=medians,
        runs=a.runs,
        tree_ms=a.tree_ms,
        rejected=failures,
        stdout_sha256=refs,
        sizes={name: path.stat().st_size for name, path in paths.items()},
    )
    return winner, summary, samples


def publish(result, dest, report, summary, samples):
    winner = summary["recommended"]
    with report.open("x", encoding="utf-8") as stream:
        json.dump(dict(**summary, samples=samples), stream, indent=2, ensure_ascii=False)
    os.link(result, dest)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Seçilen sürüm {winner} → {dest}\nRapor → {report}")
