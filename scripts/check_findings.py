import json
import math
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = "project commit file function cause limits reproduce status".split()
METRICS = ("seconds", "peak_kib")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def samples(rows, count):
    require(isinstance(rows, list) and len(rows) == count, "Ölçüm sayısı yanlış")
    for row in rows:
        for key in (*METRICS, "cpu_seconds"):
            v = row[key]
            require(type(v) in (float, int) and math.isfinite(v) and v > 0, "Ölçüm geçersiz")
        for stream in ("stdout", "stderr"):
            require(digest(row[stream]), "Akış özeti geçersiz")


def passes(before, after):
    ratios = []
    wins = []
    for key in METRICS:
        a, b = ([row[key] for row in rows] for rows in (before, after))
        ratios.append(statistics.median(b) / statistics.median(a))
        wins.append(sum(x > y for x, y in zip(a, b)))
    return max(ratios) <= 1.05 and any(r <= 0.97 and w >= 5 for r, w in zip(ratios, wins))


def project_sample(row, count, metric):
    value = row.get(metric)
    return (
        type(row.get(count)) is int
        and row[count] > 0
        and type(value) in (float, int)
        and math.isfinite(value)
        and value >= 0
    )


def validate(data, repo, commit, patch):
    for field in FIELDS:
        require(isinstance(data[field], str) and data[field].strip(), f"Eksik alan — {field}")
    require(
        (data["project"], data["commit"]) == (repo, commit)
        and re.fullmatch("[a-f0-9]{40}", commit),
        "Sürüm uyuşmuyor",
    )
    require(
        data["reproduce"] == "bash scripts/ecosystem/reproduce.sh " + repo.split("/")[1],
        "Komut uyuşmuyor",
    )
    status = data["status"]
    require(status in ("confirmed", "rejected", "unfixed", "none"), "Durum geçersiz")
    require((patch is not None) == (status == "confirmed"), "Yama ile karar çelişiyor")
    if patch is not None:
        file = data["file"]
        require(
            patch.startswith(f"--- a/{file}\n+++ b/{file}\n@@ ")
            and any(line.startswith("+") for line in patch.splitlines()[3:]),
            "Yama hedefi yanlış",
        )
    ev = data["evidence"]
    for field in ("repetition", "upstream"):
        require(isinstance(ev[field], str) and ev[field].strip(), "Kanıt eksik")
    samples(ev["scale"], 4)
    hot = ev["hotspots"]
    require(isinstance(hot, list) and 1 <= len(hot) <= 3, "Profil eksik")
    for row in hot:
        require(
            all(isinstance(row[k], str) and row[k].strip() for k in ("file", "function"))
            and type(row["line"]) is int
            and row["line"] > 0
            and (
                project_sample(row, "calls", "self_ms")
                or project_sample(row, "samples", "sample_percent")
            ),
            "Profil satırı geçersiz",
        )
    require(data["function"] in [r["function"] for r in hot], "İşlev profilde yok")
    tests = data["tests"]
    require(isinstance(tests["before"], str) and tests["before"].strip(), "Test sonucu eksik")
    before, after = data["before"], data["after"]
    if status in ("unfixed", "none"):
        require(
            before == after == ev["checks"] == [] and tests["after"] is None,
            "Beklenmeyen karşılaştırma",
        )
        return
    samples(before, 7)
    samples(after, 7)
    require(isinstance(tests["after"], str) and tests["after"].strip(), "Yama testi eksik")
    require(
        isinstance(ev["checks"], list)
        and len(ev["checks"]) == 2
        and all(map(digest, ev["checks"])),
        "Ayrı girdi eksik",
    )
    same = all(row[k] == ev["scale"][2][k] for row in before + after for k in ("stdout", "stderr"))
    accepted = same and tests["before"] == tests["after"] and passes(before, after)
    require(accepted == (status == "confirmed"), "Karar ölçümlerle uyuşmuyor")


def main():
    pins = [
        line.split() for line in (ROOT / "scripts/ecosystem/projects.txt").read_text().splitlines()
    ]
    names = {repo.split("/")[1] for repo, _, _ in pins}
    folder = ROOT / "findings"
    require(
        len(names) == 10 and names == {d.name for d in folder.iterdir() if d.is_dir()},
        "Proje listesi uyuşmuyor",
    )
    for repo, commit, _ in pins:
        path = folder / repo.split("/")[1]
        try:
            require((path / "README.md").read_text().strip(), "Teslim notu boş")
            patch = path / "fix.patch"
            validate(
                json.loads((path / "finding.json").read_text()),
                repo,
                commit,
                patch.read_text() if patch.exists() else None,
            )
        except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError) as error:
            raise SystemExit(f"{repo} — {error}") from error
    print("10 bulgu paketi doğrulandı.")


if __name__ == "__main__":
    main()
