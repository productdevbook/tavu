# Ürün API’sinde eşzamanlılık ve gecikme

Namespace 8x16 makinesinde [ürün API’si](../example/products.cjs) ile 48 koşu yapıldı. 12.653.355 yanıtın tamamında HTTP 200 ve beklenen gövde doğrulandı. [Ham sonuçlar](../benchmarks/latency-namespace.json) her koşunun süresini, yanıt sayısını, gecikme dağılımını ve sunucu belleğini içerir.

64 eşzamanlı istekte Bun’ın `--smol` ayarı tepe PSS medyanını %9,4 düşürdü. Hız %3,6 düştü, p99 gecikmesi %5,5 arttı. Node.js’in `--optimize-for-size` ayarı aynı yükte PSS’yi %8,1 düşürdü. Hız %6,5 düştü, p99 %6,3 arttı. Bu iki ayar için yüksek yükte aynı anda hız ve RAM kazancı görülmedi.

| Eşzamanlı istek | Komut | İstek/sn | p95 (µs) | p99 (µs) | PSS (MiB) |
|---:|---|---:|---:|---:|---:|
| 1 | `node` | 8820 | 143,0 | 200,0 | 72,70 |
| 1 | `node --optimize-for-size` | 9005 | 137,5 | 194,5 | 71,41 |
| 1 | `bun` | 10140 | 121,5 | 160,0 | 59,88 |
| 1 | `bun --smol` | 9824 | 128,5 | 175,5 | 58,78 |
| 16 | `node` | 47904 | 713,0 | 1014,0 | 72,47 |
| 16 | `node --optimize-for-size` | 46331 | 732,0 | 1035,0 | 69,89 |
| 16 | `bun` | 94342 | 480,5 | 754,5 | 65,63 |
| 16 | `bun --smol` | 90148 | 562,5 | 820,5 | 62,51 |
| 64 | `node` | 53081 | 2315,0 | 3030,0 | 75,15 |
| 64 | `node --optimize-for-size` | 49647 | 2510,0 | 3220,0 | 69,04 |
| 64 | `bun` | 108630 | 1395,0 | 1985,0 | 75,74 |
| 64 | `bun --smol` | 104707 | 1445,0 | 2095,0 | 68,65 |

## Yöntem

Node.js 24.22.1 ve Bun 1.5.0 aynı `node:http` dosyasını çalıştırdı. Sunucu 0–3 ve istemci 4–7 sanal işlemcilerini kullandı. Her ayar ve eşzamanlılık düzeyi için dört turda birer yeni sunucu başlatıldı. Sıra her turda değişti. Bir saniyelik ısınmadan sonra beş saniye boyunca yerel HTTP/1.1 istekleri gönderildi. Son isteklerin tamamlanması süreye dahildir. Her işçi yanıtı doğruladıktan sonra yeni istek başlatır. Dış ağ ve veritabanı gecikmesi ölçülmedi.

Tabloda saniyedeki istek toplam başarılı istek sayısının toplam süreye bölümüdür. p95 ve p99 sütunları her koşunun ayrı yüzdeliklerinin medyanını gösterir. PSS dört sunucunun örneklenmiş tepe değerlerinin medyanıdır. Küçük farklar tekrarlarda değişebilir. Bu karşılaştırma çalışma ortamı ayarlarını doğrudan ölçer. Sonuçlar Tavu’nun bu ayarları seçtiği anlamına gelmez.

```bash
scripts/namespace_gate.sh .work/yeni-gecikme latency
```

Komut geçici ücretli bir makine açar ve sonuçları çıktı dizinindeki `reports.tgz` arşivine indirir. Başka deneyler için yeni bir dizin adı seçin.
