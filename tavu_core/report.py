"""Offline Turkish HTML reports. No remote content or client-side scripts."""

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
    "release": "Özgün",
    "source": "Kaynak kopyası",
    "full-table": "Tüm satırları tutan önbellek",
    "v8-small": "V8 boyut optimizasyonu",
    "tier-one": "JVM · TieredStopAtLevel=1",
    "v8-serial": "V8 · Tek iş parçacığında çöp toplama",
    "bun-gc": "Bun · Eşzamanlı çöp toplama kapalı",
    "bun-smol": "Bun düşük bellek modu",
    "go-gc-150": "Go · GOGC=150",
    "go-gc-50": "Go · GOGC=50",
    "arenas": "Bellek havuzları",
    "trim": "Belleği iade et",
    "combined": "Birleşik ayarlar",
    "mmap": "Bellek eşleme",
    "workers6": "Süreç hedefi 6",
    "workers10": "Süreç hedefi 10",
    "client": "Kısa JVM işi",
    "serial-gc": "Seri çöp toplama",
    "candidate": "Aday",
    "bolt": "BOLT",
    "inline": "Küçük işlevler",
    "inline32": "BOLT · 32 bayt eşiği",
    "profile": "Profil",
}
MEMORY = {"tree_pss_kib": "Tepe PSS", "peak_kib": "Tepe RSS", "anon_rss_kib": "Anonim RSS toplamı"}


def name(key):
    if "+" in key:
        return " + ".join(name(part) for part in key.split("+"))
    if key.startswith("go-procs-") and key[9:].isdigit():
        return f"Go · GOMAXPROCS={int(key[9:])}"
    if key.startswith("omp-") and key[4:].isdigit():
        return f"OpenMP · {int(key[4:])} iş parçacığı"
    return escape(NAMES.get(key, key))


def number(value):
    return f"{value:,.1f}".replace(",", " ").replace(".", ",")


def tile(label, value, note=""):
    return f'<div class="tile">{escape(label)}<b>{value}</b><small>{note}</small></div>'


def comparison(value, base):
    if not base:
        return "—"
    change = (value / base - 1) * 100
    if abs(change) < 0.05:
        return "Aynı"
    return (
        f'<span class="{"pos" if change < 0 else "neg"}">'
        f"{'−' if change < 0 else '+'}%{number(abs(change))}</span>"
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
        return "—" if value is None else f"{int(value):,}".replace(",", " ")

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
            f"<details><summary>{total}</summary>" + table(["Bölüm", "Bayt"], rows) + "</details>"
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
        "<h3>Mach-O ve PE32+ başlıkları</h3>"
        "<p>Her satır bir mimariyi gösterir. İşlev başlangıçları Mach-O, özel durum "
        "kayıtları PE32+ içindir. Çizgi, geçerli bir sayı bulunmadığını gösterir. "
        "Bu kayıtlar toplam işlev sayısını veya çalışma süresini göstermez.</p>"
        + table(
            [
                "Program",
                "Biçim",
                "Mimari",
                "Kod (bayt)",
                "Sembol kaydı",
                "İşlev başlangıcı",
                "Özel durum kaydı",
            ],
            rows,
        )
    )


def show_analysis(report):
    files = [entry for entry in report["files"] if entry["format"] == "ELF"]
    counts = report["files_with_possible_loop_calls"]
    total = sum(entry["static_counts"]["instructions"] for entry in files)
    text = '<div class="tiles">'
    text += tile("ELF dosyası", str(len(files)))
    text += tile("Makine komutu", f"{total:,}".replace(",", " "))
    text += tile("Kopyalama", str(int(counts.get("copy", 0))), "Dosya sayısı")
    text += tile("Bellek ayırma", str(int(counts.get("allocate", 0))), "Dosya sayısı")
    text += "</div><p>Son iki sütun, 512 bayta kadar geriye atlayan dallarda adı çözülebilen çağrıların görüldüğü bölgeleri sayar. Sayılar çalışma sıklığını veya bir hatayı kanıtlamaz.</p>"
    rows = []
    for entry in files:
        count = entry["static_counts"]
        sites = entry["short_backward_edges_with_calls"]
        rows.append(
            [
                escape(entry["name"]),
                escape(entry["arch"]),
                "—"
                if entry.get("text_bytes") is None
                else f"{int(entry['text_bytes']):,}".replace(",", " "),
                f"{count['instructions']:,}".replace(",", " "),
                str(int(sites.get("copy", 0))),
                str(int(sites.get("allocate", 0))),
            ]
        )
    if files:
        text += table(["Program", "Mimari", ".text (bayt)", "Komut", "Kopyalama", "Ayırma"], rows)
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
            "array-spread-to-push": "Dizinin tümünü kopyalama",
            "array-concat-to-push": "Her adımda dizi birleştirme",
            "list-copy-to-append": "Listenin tümünü kopyalama",
            "copy-sum": "Dizi kopyalamadan doğrudan toplama",
            "owned-json": "Yerel kayıt dizisinde gereksiz JSON kopyası",
            "static-table-json": "Sabit sayısal tablo için sınırlı JSON önbelleği",
            "sum-range": "range değerlerini ara kopya olmadan toplama",
            "stream-sum": "Ara liste üzerinden toplama",
        }
        note = ", ".join(escape(labels.get(key, key)) for key in rules)
        if detail.get("strategy") == "stride":
            note += " · Yalnızca istenen gruptaki satırları oluştur"
        scripts.append(
            [
                escape(entry["name"]),
                lines or "—",
                note or ("Atlandı" if detail.get("skip") else "Eşleşme yok"),
            ]
        )
    if scripts:
        text += "<h3>Kaynak kodda adaylar</h3>" + table(["Betik", "Satır", "İşlem"], scripts)
    if report.get("errors"):
        text += f'<p class="neg">{len(report["errors"])} dosya analiz edilemedi.</p>'
    return text


def missed_gain(metric, ratio):
    gain = 100 * (1 - ratio)
    if gain < 0:
        return f"{metric} kullanımı arttı" if metric == "bellek" else "süre arttı"
    if gain == 0:
        return f"{metric} değişmedi"
    # Never round a rejected candidate up to the 3% threshold.
    shown = f"{gain:.3f}".replace(".", ",")
    if shown == "3,000":
        return f"{metric} kazancı %3 altında"
    if shown == "0,000":
        return f"{metric} kazancı %0,001 altında"
    return f"{metric} kazancı %{shown} (gereken en az %3)"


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
            reasons.append("Özgün ölçüm sıfır, oran hesaplanamadı")
        else:
            if ratios["seconds"] > policy.time_limit:
                reasons.append(
                    "süre artışı %5 üzerinde"
                    if goal == "memory"
                    else missed_gain("süre", ratios["seconds"])
                )
            if ratios[memory] > policy.memory_limit:
                reasons.append(
                    "bellek artışı %5 üzerinde"
                    if goal == "speed"
                    else missed_gain("bellek", ratios[memory])
                )
            if ratios["cpu_seconds"] > policy.cpu_limit:
                reasons.append(
                    "CPU süresi artışı %5 üzerinde" if goal == "memory" else "CPU süresi arttı"
                )
            for latency in ("p95_us", "p99_us"):
                if ratios.get(latency, 1) > 1:
                    reasons.append(f"{latency[:3]} gecikmesi arttı")
            for latency, wins_latency in check.get("latency_paired_wins", {}).items():
                wins_latency = int(wins_latency)
                if wins_latency < required:
                    reasons.append(
                        f"{latency[:3]} eşleşmesi {wins_latency}/{runs}, gereken en az {required}"
                    )
            wins = int(check["paired_wins"])
            if wins < required:
                label = {
                    "both": "birlikte kazanç",
                    "speed": "süre kazancı",
                    "memory": "bellek kazancı",
                }[goal]
                reasons.append(f"{label} {wins}/{runs}, gereken en az {required}")
        result = ", ".join(reasons) or f"ölçütler sağlandı ({wins}/{runs})"
        items.append(f"<li><strong>{name(key)}</strong> · {result}</li>")
    return "<details><summary>Seçim gerekçesi</summary><ul>" + "".join(items) + "</ul></details>"


def elf_summary(info):
    if not info:
        return ""
    descriptions = {
        "embedded": "Semboller programın içinde.",
        "external": "Ayrı sembol dosyası doğrulandı ve geçici bir kopyada birleştirildi.",
        "stripped": "Sembol tablosu yok. İşlev sınırları eksik olabilir.",
    }
    text = descriptions.get(info.get("symbols"), "")
    if info.get("debug_crc_checked"):
        text += " Build ID ve CRC32 eşleşti."
    if info.get("relocations"):
        text += " Kod yer değiştirme tablosu mevcut."
    result = f"<p>{text}</p>"
    if info.get("rewrites"):
        rows = [
            [name(key), str(int(value["changed"])), str(int(value["total"]))]
            for key, value in info["rewrites"].items()
        ]
        result += table(["BOLT adayı", "Değişen işlev", "Algılanan işlev"], rows)
    return result


def native_profile(info):
    text = f"<h3>ELF çalışma profili · {int(info['inputs'])} girdi</h3>"
    rows = [
        [escape(entry["function"]), f"{int(entry['entries']):,}".replace(",", " ")]
        for entry in info["hot_entries"]
    ]
    if not rows:
        return text + "<p>İşlevler arası adlandırılmış giriş kaydı bulunamadı.</p>"
    text += "<p>BOLT sayaçları, başka bir işlevden giriş noktasına yapılan geçişleri toplar. Bu sayı işlevin harcadığı CPU süresini göstermez.</p>"
    return text + table(["Hedef işlev", "Giriş sayısı"], rows)


def sustained_section(result, runs, goal="both"):
    candidate = result["candidate"]
    text = f"<h3>Sürekli yük kontrolü · {name(candidate)}</h3>"
    if "failed" in result:
        return text + f'<p class="neg">{name(result["failed"])} · {escape(result["reason"])}</p>'
    text += f"<p>Koşu başına {int(result['duration'])} saniye. Süre ve CPU maliyeti başarılı istek başına hesaplandı. PSS sunucu ağacının tepe değeridir.</p>"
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
        headings = [f"Girdi {index + 1}", "İstek/sn", "CPU (µs/istek)", "PSS (MiB)"]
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
        raise ValueError("Karşılaştırma sonucu eksik")
    label = (
        "Özgün sürüm korundu."
        if selected == "release"
        else f"Seçilen sürüm <strong>{name(selected)}</strong>."
    )
    goal = report.get("goal", "both")
    text = f"<p>{label} {len(cases)} girdi grubu."
    if report.get("goal") in GOALS:
        text += f" Hedef · {GOALS[goal].label} ({escape(goal)})."
    if report.get("runs"):
        text += f" Her sürüm için {int(report['runs'])} tekrar."
    text += "</p>"
    extra = (
        report.get("verification", {}).get("extra_cases")
        if isinstance(report.get("verification"), dict)
        else 0
    )
    if extra:
        text += f"<p>Seçilen sürüm ayrıca {int(extra)} girdide çıktı kontrolünden geçti. Bu girdiler süre hesabına katılmadı.</p>"
    text += elf_summary(report.get("analysis", {}).get("elf"))
    if report.get("analysis", {}).get("profile"):
        text += native_profile(report["analysis"]["profile"])
    if report.get("analysis", {}).get("combinations"):
        text += "<p>Birleşik adaylar birden fazla ayarı veya kod değişikliğiyle birlikte bir ayarı sınar. Seçim için ön denemeden ayrı ölçümler kullanıldı.</p>"
    warning = report.get("analysis", {}).get("warning")
    if warning:
        text += f'<p class="neg">{escape(warning)}</p>'
    if "confirmation" in report:
        attempts = [*report.get("confirm_policy", {}).get("prior", []), report["confirmation"]]
        for position, confirm in enumerate(attempts, 1):
            text += f"<h3>İkinci ölçüm · {position}/{len(attempts)} · {int(confirm['runs'])} tekrar</h3>"
            for i, rows in enumerate(confirm["medians"]):
                text += table(
                    [f"Girdi {i + 1}", "Süre (ms)", "CPU (ms)", unit],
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
        text += "<h3>İlk seçim</h3>"
    if "sustained" in report:
        for attempt in report.get("sustain_policy", {}).get("prior", []):
            text += sustained_section(attempt, report["runs"], goal)
        text += sustained_section(report["sustained"], report["runs"], goal)
        text += "<h3>İlk seçim · sabit iş miktarı</h3>"
    if "tabs" in report:
        text += (
            f"<p>{escape(report.get('version', 'Chromium'))} · {int(report['tabs'])} sekme, {int(report['sites'])} yerel site. "
            f"Yükleme sonrası bekleme {int(report.get('settle_seconds', 0))} saniye. "
            "Süre tarayıcının başlamasını ve sayfaların yüklenmesini kapsar. "
            "RssAnon toplamı bazı paylaşılan sayfaları birden fazla kez sayabilir.</p>"
        )
    if report.get("workload") == "file":
        text += "<p>Her koşuda yeni bir dosya üretildi. Dosya içeriğinin, standart çıktının ve hata akışının özetleri karşılaştırıldı.</p>"
    if report.get("workload") == "service":
        text += "<p>Süre istemci iş yüküne, CPU ve örneklenen PSS sunucuya aittir.</p>"
    for i, stats in enumerate(cases, 1):
        base, pick = stats["release"], stats[selected]
        if len(cases) > 1:
            text += f"<h3>Girdi {i}</h3>"
        if selected != "release":
            text += '<div class="tiles">'
            for key, title, scale, suffix in (
                ("seconds", "Süre", 1000, "ms"),
                ("cpu_seconds", "CPU süresi", 1000, "ms"),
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
            ["Sürüm", "Süre (ms)", "Fark", "CPU (ms)", unit + " (MiB)", "Fark"],
            rows,
            list(stats).index(selected),
        )
        text += decision(report, i - 1, memory)
    if report.get("rejected"):
        text += (
            "<p>Testi tamamlayamayanlar " + ", ".join(name(k) for k in report["rejected"]) + ".</p>"
        )
    return text


def show_profile(report):
    measured = report["measured"]
    text = "<p>Tek koşu. İşlev dağılımı ayrı bir profil koşusundan gelir.</p>"
    text += '<div class="tiles">'
    for key, title, scale, unit in (
        ("seconds", "Süre", 1000, "ms"),
        ("cpu_seconds", "CPU süresi", 1000, "ms"),
        ("peak_kib", "Tepe RSS", 1 / 1024, "MiB"),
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
        labels = ["Örnek", "Örnek payı (%)"] if sampled else ["Çağrı", "Kendi süresi (ms)"]
        rows = []
        for fn in report["hotspots"]:
            where = escape(fn["file"]) + " · " + str(int(fn["line"])) if fn["line"] else "—"
            count = fn["samples" if sampled else "calls"]
            cost = fn["sample_percent" if sampled else "self_ms"]
            rows.append([escape(fn["function"]), where, str(int(count)), number(cost)])
        text += table(["İşlev", "Dosya ve satır", *labels], rows)
    return text


def show_tabs(report):
    text = "<p>Her aşamanın son 120 saniyesindeki anonim RSS toplamının medyanı. Aynı sayfaları gösteren iki ayrı tarayıcı karşılaştırıldı. Bellek sayfaları birden fazla sayılabilir.</p>"
    rows = []
    for sample in report["tab_stages"]:
        base = sample["baseline_kib"]
        test = sample["extension_kib"]
        rows.append(
            [str(int(sample[key])) for key in ("trial", "tabs", "discarded")]
            + [number(base / 1024), number(test / 1024), comparison(test, base)]
        )
    text += table(["Deney", "Sekme", "Boşaltılan", "Özgün (MiB)", "Uzantı (MiB)", "Fark"], rows)
    if report["checks_passed"]:
        text += "<p>Deneylerin sonunda form verisi korundu ve seçilen boşaltılmış sekme yeniden yüklendi.</p>"
    return text


def scanner_section(report):
    count = sum(int(item["instructions"]) for item in report["inputs"])
    text = f"<p>{len(report['inputs'])} program, {count:,} makine komutu. Her sürüm {int(report['runs'])} kez sırayla çalıştırıldı. Ölçümler objdump süresini içerir.</p>"
    if report["identical"]:
        text += "<p>İki tarayıcının bütün analiz sayaçları eşleşti.</p>"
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
    return text + table(["Tarayıcı", "Süre (ms)", "CPU (ms)", "Tepe RSS (MiB)"], rows)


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
        raise ValueError("Boyut karşılaştırması için hatasız analiz raporları gerekli")
    sizes = {}

    def add(key, value):
        if key in sizes:
            raise ValueError(f"Birden fazla eşleşme var — {key[0]} ({key[1]})")
        if type(value) is not int or value < 0:
            raise ValueError("Bayt sayısı negatif olmayan bir tam sayı olmalı")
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
        raise ValueError("Analiz raporunda derlenmiş program bulunamadı")
    return sizes


def size_diff(reports):
    if len(reports) != 2:
        raise ValueError("--size-diff için sırasıyla eski ve yeni iki analiz raporu gerekli")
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
            delta = "Eklendi"
        elif new is None:
            delta = "Kaldırıldı"
        else:
            delta = f"{new - old:+,}".replace(",", " ") if new != old else "0"
        scope = ".text" if kind == "ELF" else "Kod"
        rows.append(
            [
                escape(name),
                kind,
                "Dosya" if arch is None else scope + " · " + escape(arch),
                "—" if old is None else f"{old:,}".replace(",", " "),
                "—" if new is None else f"{new:,}".replace(",", " "),
                delta,
            ]
        )
    return (
        "<section><h2>Boyut farkları (bayt)</h2>"
        f"<p>Eski rapor: {escape(reports[0][0])} · Yeni rapor: {escape(reports[1][0])}</p>"
        "<p>Kod bölümleri dosya boyutuna dahildir. Boyut farkı çalışma hızını göstermez.</p>"
        + table(["Program", "Biçim", "Kapsam", "Eski", "Yeni", "Fark"], rows)
        + "</section>"
    )


def page(reports, *, compare_sizes=False):
    diff = size_diff(reports) if compare_sizes else ""
    sections = []
    links = []
    back = '<a class="back" href="#top">↑ Başa dön</a>' if len(reports) > 3 else ""
    for i, (title, report) in enumerate(reports):
        section = section_body(report)
        sections.append(f'<section id="r{i}"><h2>{escape(title)}</h2>{section}{back}</section>')
        links.append(f'<a href="#r{i}">{escape(title)}</a>')
    menu = "<nav>" + "".join(links) + "</nav>" if len(links) > 1 else ""
    if len(links) > 5:
        decisions = [r["recommended"] for _, r in reports if "recommended" in r]
        menu = f"<details><summary>Tüm bölümler ({len(links)})</summary>{menu}</details>"
        if decisions:
            original = decisions.count("release")
            totals = tile("Karşılaştırma", str(len(decisions)))
            totals += tile("Aday seçildi", str(len(decisions) - original))
            totals += tile("Özgün kaldı", str(original))
            menu = '<div class="overview"><div class="tiles">' + totals + "</div></div>" + menu
    return f"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Tavu · Ölçümler</title><style>{CSS}</style></head>
<body><main id="top"><header><div class="brand">Tavu</div><h1>Performans ölçümleri</h1>
<p>Sürüm karşılaştırmaları medyan değerleri gösterir. Eksi değerler özgün sürüme göre azalmayı belirtir.
Sonuçlar kullanılan makineye ve test girdilerine bağlıdır.</p></header>
{diff}{menu}{"".join(sections)}</main></body></html>"""


def write_report(destination, reports, *, compare_sizes=False):
    try:
        text = page(reports, compare_sizes=compare_sizes)
    except (AttributeError, IndexError, KeyError, TypeError, ArithmeticError) as error:
        raise ValueError("Karşılaştırma, profil veya analiz raporu bekleniyor") from error
    with destination.open("x", encoding="utf-8") as file:
        file.write(text)


def report_command(a):
    rows = [(path.stem, json.loads(path.read_text(encoding="utf-8"))) for path in a.inputs]
    write_report(a.output, rows, compare_sizes=a.size_diff)
    print(a.output.absolute())


def add_report(commands):
    p = commands.add_parser(
        "report", help="Analiz ve karşılaştırma sonuçlarından çevrimdışı HTML oluştur"
    )
    p.add_argument("inputs", nargs="+", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument(
        "--size-diff",
        action="store_true",
        help="İki analizdeki dosya ve kod boyutlarını karşılaştır",
    )
    p.set_defaults(handler=report_command)
