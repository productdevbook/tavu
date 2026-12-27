"""Offline checks for a local optimize bundle. No target execution."""

import hashlib
import json
import math
import os
from pathlib import Path

from . import VERSION
from .goals import GOALS
from .measure import medians_of

REQUIRED = {"run", "report.json", "report.html"}


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Normal dosya bekleniyor — {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def seal(folder, goal="both"):
    files = {p.name: digest(p) for p in sorted(folder.iterdir())}
    with (folder / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(schema=1, tavu=VERSION, goal=goal, files=files), stream, indent=2)
        stream.write("\n")


def validate_samples(report, goal="both"):
    from .optimize import joint_choice

    samples = report["samples"]
    count = report["runs"]
    memory = report["memory"]
    if (
        memory not in ("peak_kib", "anon_rss_kib", "tree_pss_kib")
        or type(count) is not int
        or count < 3
        or not samples
    ):
        raise ValueError("Ölçüm bilgisi eksik")
    candidates = set(samples[0])
    if "release" not in candidates:
        raise ValueError("Özgün sürüm eksik")
    metrics = {"seconds", "cpu_seconds", memory}
    for rows in samples:
        if set(rows) != candidates:
            raise ValueError("Girdilerin aday listeleri farklı")
        for runs in rows.values():
            if len(runs) != count:
                raise ValueError("Tekrar sayısı tutarsız")
            for row in runs:
                if not metrics.issubset(row) or any(
                    type(v) not in (int, float) or not math.isfinite(v) or v < 0
                    for v in row.values()
                ):
                    raise ValueError("Geçersiz ölçüm değeri")
    medians = [medians_of(rows) for rows in samples]
    if medians != report["medians"]:
        raise ValueError("Medyanlar ham ölçümlerle uyuşmuyor")
    pick, evidence = joint_choice(samples, medians, memory, goal)
    if report["comparison"] != evidence:
        raise ValueError("Karşılaştırma ham ölçümlerle uyuşmuyor")
    return pick


def validate_report(report):
    from .optimize import EMPTY

    goal = report.get("goal", "both")
    if not isinstance(goal, str) or goal not in GOALS:
        raise ValueError("Geçersiz seçim hedefi")
    pick = validate_samples(report, goal)
    samples, count, memory = report["samples"], report["runs"], report["memory"]
    if report["runtime"] != "chromium" or "tabs" not in report:
        extra = report["verification"]
        for group, n in [(report, len(samples)), (extra, extra["extra_cases"])]:
            outputs = group["stdout_sha256"]
            files = group["file_sha256"] if report["workload"] == "file" else [EMPTY] * len(outputs)
            if len(outputs) != n or len(files) != n:
                raise ValueError("Girdi sayısı tutarsız")
            if any(a == b == EMPTY for a, b in zip(outputs, files)):
                pick = "release"
    if "confirm_policy" in report and "confirmation" not in report:
        raise ValueError("İkinci ölçüm eksik")
    if "confirmation" in report:
        from .sustain import shortlist

        final = report["confirmation"]
        policy = report.get("confirm_policy", dict(limit=1, runs=final["runs"], prior=[]))
        ranked = shortlist(report["comparison"], memory, goal)
        if (
            pick == "release"
            or not ranked
            or ranked[0] != pick
            or report["workload"] not in ("command", "file")
            or type(policy["limit"]) is not int
            or policy["limit"] < 1
            or type(policy["runs"]) is not int
            or not isinstance(policy["prior"], list)
        ):
            raise ValueError("İkinci ölçüm ayarları geçersiz")
        attempts = [*policy["prior"], final]
        limit = min(policy["limit"], len(ranked))
        if len(attempts) > limit:
            raise ValueError("İkinci ölçüm aday sınırı aşıldı")
        for i, confirm in enumerate(attempts):
            if (
                confirm["memory"] != memory
                or len(confirm["samples"]) != len(samples)
                or confirm["runs"] != policy["runs"]
                or set(confirm["samples"][0]) != {"release", ranked[i]}
            ):
                raise ValueError("İkinci ölçüm ilk seçimle uyuşmuyor")
            pick = validate_samples(confirm, goal)
            stop = pick != "release" or i + 1 == limit
            if confirm["recommended"] != pick or stop != (i + 1 == len(attempts)):
                raise ValueError("İkinci ölçümün kararı veya deneme sırası tutarsız")
    if "sustain_policy" in report and "sustained" not in report:
        raise ValueError("Sürekli yük sonucu eksik")
    if "sustained" in report:
        from .sustain import validate_attempts

        if report["workload"] != "service" or memory != "tree_pss_kib":
            raise ValueError("Sürekli yük yalnız sunucu ölçümleri için geçerli")
        pick = validate_attempts(report, pick, count)
    if report["recommended"] != pick:
        raise ValueError("Kaydedilen seçim ölçümlerle uyuşmuyor")
    return pick


def verify_bundle(folder):
    try:
        index = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        files = index["files"]
        if index["schema"] != 1 or not isinstance(files, dict) or not REQUIRED.issubset(files):
            raise ValueError("Geçersiz sonuç paketi")
        for name, value in files.items():
            if name in ("", ".", "..") or Path(name).name != name or digest(folder / name) != value:
                raise ValueError(f"Dosya değişmiş veya geçersiz — {name}")
        if not os.access(folder / "run", os.X_OK):
            raise ValueError("Başlatıcı çalıştırma izni eksik")
        result = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        if index.get("goal") != result.get("goal"):
            raise ValueError("Paket ve rapor hedefleri uyuşmuyor")
        return validate_report(result)
    except (AttributeError, KeyError, IndexError, TypeError, ArithmeticError) as error:
        raise ValueError("Eksik veya bozuk sonuç paketi") from error


def command(a):
    winner = verify_bundle(a.folder)
    print(f"Dosyalar, medyanlar ve seçim tutarlı · {winner}")


def add_verify(commands):
    p = commands.add_parser("verify", help="Sonuç dosyalarını ve seçimi çalıştırmadan doğrula")
    p.add_argument("folder", type=Path)
    p.set_defaults(handler=command)
