# Sabit ürün tablosunda JSON üretimi

[Ürün API’si](../example/products.cjs) 256 ürünü sekiz kategoriye ayırıyor. Aynı kategoriyi isteyen her kullanıcı aynı yanıtı alıyor. Tavu ilk sorguda filtreleme, toplama ve JSON üretimini özgün sırayla yapıyor. Sonraki sorgularda aynı anahtar için yalnızca JSON metnini yeniden kullanıyor.

## Doğrudan ölçüm

Namespace 8x16 makinesinde Node.js v24.22.1 ve Bun 1.5.0 ile 48 koşu yapıldı. 17.823.213 istekte HTTP 200 ve beklenen gövde doğrulandı. Her hücre özgün komut → dönüştürülmüş kopya sırasındadır. İki ortamda da aynı kopya, ek çalışma zamanı bayrağı olmadan kullanıldı.

| Ortam | Eşzamanlı istek | Toplam yanıt | İstek/sn | Tepe PSS (MiB) | p99 (µs) |
|---|---:|---:|---:|---:|---:|
| Node.js | 1 | 200.587 → 212.748 | 10.029 → 10.637 | 72,75 → 72,96 | 156 → 155 |
| Bun | 1 | 226.657 → 221.790 | 11.333 → 11.089 | 60,11 → 58,68 | 135 → 134 |
| Node.js | 16 | 1.043.450 → 1.686.477 | 52.168 → 84.320 | 72,55 → 72,36 | 958,5 → 735,5 |
| Bun | 16 | 2.396.286 → 2.760.635 | 119.808 → 138.028 | 65,84 → 65,28 | 652 → 625,5 |
| Node.js | 64 | 1.128.385 → 1.981.446 | 56.405 → 99.053 | 74,58 → 72,61 | 2.710 → 1.990 |
| Bun | 64 | 2.610.664 → 3.354.088 | 130.519 → 167.688 | 78,19 → 75,37 | 1.665 → 1.455 |

64 eşzamanlı istekte her iki ortam dört turun dördünde de hızlandı. Tek eşzamanlı istekte Bun’ın toplam hızı %2,15 düştü ve Node.js’in PSS değeri %0,29 arttı. Küçük farklar ölçümden ölçüme değişebilir. Bu deney doğrudan CPU süresi ölçmedi.

Her koşuda yeni sunucu bir saniye ısındı. Beş saniyelik yükün sonunda devam eden istekler tamamlandı. Sunucu 0–3 ve istemci 4–7 numaralı işlemcilerde çalıştı. Komut sırası döndürüldü. Hız toplam doğru yanıt sayısının toplam ölçüm süresine bölümüdür. Bellek sütunu yaklaşık 40 ms arayla örneklenen sunucu PSS tepe değerlerinin medyanıdır. p99 her koşudaki 99. yüzdeliklerin medyanıdır.

Deney sırasında yerel betik değişince arşiv indirme adımı kesildi. [48 ham kayıt](../benchmarks/products-namespace.json) istemcinin eksiksiz koşu günlüğünden alındı. Özet yeniden hesaplandı. Çalıştırıcıların ve dönüştürülen dosyanın SHA-256 değerleri gönderilen paketle karşılaştırıldı.

## Otomatik seçim

[Ayrı seçim deneyinde](../benchmarks/products-selection.json) her komut beş kez 16.000 istekle ölçüldü. Ek doğrulama farklı başlangıç konumunu ve hatalı istekleri kapsadı. Node.js’te tek başına dönüşüm süreyi %24,0 ve CPU süresini %19,6 azalttı. PSS yalnızca %0,12 düştü. Bun’da süre %12,9 ve CPU süresi %12,5 düştü, PSS %2,1 arttı.

Bun’da dönüşüm ve `--smol` birleşimi ilk elemeyi geçti. Üç saniyelik sürekli yük sınamasında tek eşzamanlı istekte PSS %3,0 arttı. 16 eşzamanlı istekte p95 %1,5 arttı. Tavu her yükte en az %3 süre ve PSS kazancı, CPU ve gecikme koşulları aradığı için iki ortamda da özgün komutu korudu.

## Kuralın sınırları

`static-table-json` yalnızca tanıdığı `Array.from` ile kurulan sayısal tabloları, katı eşitlik filtresini, toplamı ve bu iki alanın JSON çıktısını kapsar. Tabloda en fazla 4.096 satır ve 16 alan olabilir. Önbellek süreç içinde en fazla 64 dolu sonuç saklar. Her metin en fazla 32.768 UTF-16 kod birimi uzunluğundadır. Bu sınır süreç belleğinin toplamını sınırlamaz.

Değişen ürünler, kullanıcıya özel içerik ve dış veri kaynakları bu örneğin kapsamı dışındadır. Kural standart JavaScript yerleşik işlevlerinin davranışına dayanır. Çalışma zamanında bunları değiştiren kodun eşdeğerliği garanti edilemez. Kaynak dönüşümünü kapatmak için `--no-source` kullanın.

## Doğrulama

İlk komut yerel raporu denetler. İki Namespace komutu ayrı ücretli makineler açar ve yeni çıktı dizinleri gerektirir.

```bash
python3 scripts/check_latency.py benchmarks/products-namespace.json
mkdir -p .work
scripts/namespace_gate.sh .work/yeni-source source
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/yeni-products products
```
