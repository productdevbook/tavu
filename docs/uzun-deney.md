# Beş saatlik yerel API deneyi

[Ham günlükte](../benchmarks/soak-5h.jsonl) 181 koşuda 204.218.371 doğru yanıt ve sıfır istek hatası var. Her blok dokuz komuttan oluşuyor. Son blokta süre yalnızca bir komuta yetti. Bu bloğun 4.228.467 yanıtı karşılaştırmadan çıkarıldı. Tamamlanan 20 blokta **199.989.904 yanıt** kaldı.

26 Aralık 2026 23.53 ile 27 Aralık 04.51 arasında Berlin saatine göre ölçüm yapıldı. Her koşu yeni bir sunucu başlattı. Bu nedenle sonuçlar tek bir sürecin beş saat boyunca ne kadar bellek tuttuğunu göstermiyor. En uzun tek yük 180 saniyeydi.

## 180 saniyelik altı tam blok

| İş yükü | Komut | İstek/sn | CPU µs/istek | Tepe PSS (MiB) |
|---|---|---:|---:|---:|
| Dizi | Node.js | 357 | 2.469,94 | 97,67 |
| Dizi | Node.js + push | 13.305 | 47,69 | 47,95 |
| Dizi | Bun | 334 | 2.790,40 | 75,78 |
| Dizi | Bun + push | 15.306 | 40,22 | 63,72 |
| Dizi | Bun + push + --smol | 14.332 | 42,84 | 53,90 |
| Ürün | Node.js | 11.223 | 50,31 | 33,26 |
| Ürün | Node.js + --optimize-for-size | 13.855 | 46,86 | 27,41 |
| Ürün | Bun | 16.913 | 34,88 | 55,21 |
| Ürün | Bun + --smol | 15.526 | 36,32 | 53,44 |

Dizi işinde her eklemede tüm diziyi kopyalayan döngünün `push` ile değiştirilmesi iki ortamda da hız ve tepe bellek kazandırdı. Ürün işinde Bun'ın `--smol` ayarı belleği azaltırken istek hızını da düşürdü. Bunlar bu deneye ait doğrudan karşılaştırmalardır. Tek başına bir bellek sızıntısı tanısı veya otomatik seçim kararı vermezler.

## Yöntem ve sınırlar

Deney başlangıcında sabitlenen [sunucu](https://github.com/productdevbook/tavu/blob/60c8597/example/server.cjs), [ürün API’si](https://github.com/productdevbook/tavu/blob/60c8597/example/products.cjs) ve [deney betiği](https://github.com/productdevbook/tavu/blob/60c8597/scripts/soak_api.py) kullanıldı. Güncel sunucuya sonradan eklenen yol kontrolleri ve ürün önbelleği bu deneyde yoktu. İstemci 16 eşzamanlı istekle HTTP 200 durumunu ve beklenen gövdeyi kontrol etti. İki saniyelik ısınma sayılara dahil edilmedi. İstemciyle sunucu aynı iki mantıksal işlemciyi paylaştı.

Komut sırası her blokta değişti. 30 ve 90 saniye için yedişer, 180 saniye için altı tam blok var. Hız toplam doğru yanıt sayısının toplam süreye bölümüdür. CPU maliyeti sunucu CPU süresinin doğru yanıt sayısına bölümüdür. PSS yaklaşık 250 ms aralıkla örneklendi. Tablo, koşu başına örneklenen tepe değerlerin medyanını gösterir. Günlük, tepe değeri ve seyreltilmiş geçmişi içerir. Paylaşılan sayfalar ve diğer yerel işler sonuçları etkileyebilir.

```bash
./tavu soak-report benchmarks/soak-5h.jsonl
./tavu soak-report benchmarks/soak-5h.jsonl --json
```
