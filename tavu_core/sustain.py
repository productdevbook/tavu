"""Second-stage service selection under fixed-duration, validated load."""

import math
import subprocess

from .goals import goal_metrics
from .measure import medians_of
from .service import measure_service


def normalized(row, duration, latency=False):
    for key in ("seconds", "cpu_seconds", "tree_pss_kib", "observed_seconds"):
        value = row[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError("Sürekli yük ölçümü geçersiz")
    if (
        type(row["ok"]) is not int
        or row["ok"] < 1
        or type(row["errors"]) is not int
        or row["errors"]
    ):
        raise ValueError("Sürekli yükte doğrulanmış başarılı istekler gerekli")
    if not duration <= row["seconds"] <= duration * 1.1:
        raise ValueError("İstemci süresi istenen yük süresiyle uyuşmuyor")
    if not 0 <= row["observed_seconds"] - row["seconds"] <= max(0.25, duration * 0.1):
        raise ValueError("İstemci süre bildirimi dış ölçümle uyuşmuyor")
    extra = {}
    if latency:
        times = row.get("latency_us")
        keys = ("p50", "p95", "p99", "max")
        if not isinstance(times, dict) or set(times) != set(keys):
            raise ValueError("Eksik gecikme verisi")
        values = [times[key] for key in keys]
        if (
            any(type(v) is not int or v < 1 for v in values)
            or values != sorted(values)
            or times["max"] > math.ceil(row["seconds"] * 1e6)
        ):
            raise ValueError("İstek gecikmeleri geçersiz")
        extra = {"p95_us": times["p95"], "p99_us": times["p99"]}
    elif "latency_us" in row:
        raise ValueError("Beklenmeyen gecikme verisi")
    return dict(
        **extra,
        seconds=row["seconds"] / row["ok"],
        cpu_seconds=row["cpu_seconds"] / row["ok"],
        tree_pss_kib=row["tree_pss_kib"],
    )


def evaluate(candidate, samples, runs, duration, latency=False, paired_latency=False, goal="both"):
    from .optimize import joint_choice

    if candidate == "release" or not samples or type(duration) is not int or duration < 1:
        raise ValueError("Sürekli yük aday bilgisi eksik")
    scaled = []
    for case in samples:
        if set(case) != {"release", candidate} or any(len(rows) != runs for rows in case.values()):
            raise ValueError("Sürekli yük tekrar sayısı tutarsız")
        scaled.append(
            {name: [normalized(r, duration, latency) for r in rows] for name, rows in case.items()}
        )
    medians = [medians_of(case) for case in scaled]
    winner, evidence = joint_choice(scaled, medians, "tree_pss_kib", goal)
    if latency:
        required = math.ceil(runs * 2 / 3)
        for raw, case, check in zip(scaled, medians, evidence[candidate], strict=True):
            paired = {}
            for key in ("p95_us", "p99_us"):
                ratio = case[candidate][key] / case["release"][key]
                check["ratios"][key] = ratio
                if ratio > 1:
                    check["passes"] = False
                    winner = "release"
                if paired_latency:
                    paired[key] = sum(
                        choice[key] <= baseline[key]
                        for baseline, choice in zip(raw["release"], raw[candidate], strict=True)
                    )
                    if paired[key] < required:
                        check["passes"] = False
                        winner = "release"
            if paired_latency:
                check["latency_paired_wins"] = paired
    return dict(
        candidate=candidate,
        duration=duration,
        samples=samples,
        medians=medians,
        comparison=evidence,
        recommended=winner,
    )


def confirm(a, work, candidate, cases):
    latency = getattr(a, "sustain_latency", False)
    samples = []
    for i, args in enumerate(cases):
        case = {"release": [], candidate: []}
        samples.append(case)
        for turn in range(a.runs):
            order = list(case)
            if (i + turn) % 2:
                order.reverse()
            for name in order:
                try:
                    row = measure_service(
                        a,
                        [work / ("run-" + name)],
                        [
                            *args,
                            "-duration",
                            f"{a.sustain_seconds}s",
                            *(["-latency"] if latency else []),
                        ],
                        timed=True,
                    )
                    normalized(row, a.sustain_seconds, latency)
                except (ValueError, OSError, subprocess.SubprocessError) as error:
                    return dict(
                        candidate=candidate,
                        failed=name,
                        reason=str(error) or type(error).__name__,
                        recommended="release",
                    )
                case[name].append(row)
    return evaluate(
        candidate, samples, a.runs, a.sustain_seconds, latency, latency, getattr(a, "goal", "both")
    )


def validate(result, candidate, runs, latency=False, paired_latency=False, goal="both"):
    if result["candidate"] != candidate or candidate == "release":
        raise ValueError("Sürekli yük adayı ilk seçimle uyuşmuyor")
    if "failed" in result:
        if (
            result["failed"] not in ("release", candidate)
            or not result["reason"]
            or result["recommended"] != "release"
        ):
            raise ValueError("Sürekli yük hata kaydı geçersiz")
    elif (
        evaluate(
            candidate, result["samples"], runs, result["duration"], latency, paired_latency, goal
        )
        != result
    ):
        raise ValueError("Sürekli yük kararı ölçümlerle uyuşmuyor")
    return result["recommended"]


def shortlist(evidence, memory, goal="both"):
    """Rank only candidates that passed every fixed-work case, retaining order on ties."""
    metrics = goal_metrics(goal, memory)
    scores = {}
    for name, checks in evidence.items():
        if checks and all(c["passes"] for c in checks):
            scores[name] = math.prod(
                math.prod(c["ratios"][key] for key in metrics) for c in checks
            ) ** (1 / len(checks))
    return sorted(scores, key=scores.get)


def try_candidates(a, work, ranked, cases):
    attempts = []
    for name in ranked[: a.sustain_limit or 1]:
        result = confirm(a, work, name, cases)
        attempts.append(result)
        if result["recommended"] != "release" or result.get("failed") == "release":
            break
    return attempts


def validate_attempts(report, pick, runs):
    goal = report.get("goal", "both")
    final = report["sustained"]
    if "sustain_policy" not in report:
        return validate(final, pick, runs, goal=goal)
    policy = report["sustain_policy"]
    latency = policy.get("latency", False)
    paired_latency = policy.get("latency_pairs", False)
    if type(latency) is not bool or type(paired_latency) is not bool or paired_latency > latency:
        raise ValueError("Gecikme ölçümü ayarı geçersiz")
    ranked = shortlist(report["comparison"], "tree_pss_kib", goal)
    if (
        not ranked
        or pick != ranked[0]
        or any(type(policy[k]) is not int or policy[k] < 1 for k in ("limit", "duration", "cases"))
    ):
        raise ValueError("Sürekli yük ayarları geçersiz")
    attempts = [*policy["prior"], final]
    limit = min(policy["limit"], len(ranked))
    if len(attempts) > limit:
        raise ValueError("Sürekli yük sınırı aşıldı")
    for pos, result in enumerate(attempts):
        if "failed" not in result and (
            len(result["samples"]) != policy["cases"] or result["duration"] != policy["duration"]
        ):
            raise ValueError("Sürekli yük süresi veya girdi sayısı değişti")
        outcome = validate(result, ranked[pos], runs, latency, paired_latency, goal)
        stop = outcome != "release" or result.get("failed") == "release" or pos + 1 == limit
        if stop != (pos + 1 == len(attempts)):
            raise ValueError("Sürekli yük deneme sırası tutarsız")
    return outcome
