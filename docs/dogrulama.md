# İlk seçimi yeni ölçümlerle doğrulama

`--confirm-runs N` bir komut veya dosya üretme işinde ilk aşamayı geçen adayı özgün sürümle tekrar karşılaştırır. N en az üç olmalıdır. Varsayılan olarak ikinci aşama kapalıdır. Sunucu deneyleri için `--sustain-seconds` kullanılır. Tarayıcı deneyi kendi ölçüm yolunu kullanır.

İkinci aşama aynı zamanlama girdilerini kullanır. Her girdide sürümlerin çalıştırma sırası dönüşümlü değişir. İlk aşamanın süreleri ve bellek değerleri yeni ölçümlere katılmaz. Her çalıştırmada çıktı ve hata akışları, dosya üreten görevlerde ayrıca çıktı dosyası ilk referanslarla karşılaştırılır. Bu işlem yeni girdilerde doğruluk kanıtı sağlamaz. Farklı girdiler için `--verify-cases` kullanılabilir.

Her girdide süre ve tepe bellek medyanları en az %3 düşmeli, CPU süresi artmamalıdır. Eşleştirilen koşuların en az üçte ikisinde hem süre hem bellek düşmelidir. İlk seçimde kazanan yoksa ek işlem yapılmaz. İkinci aşamada performans koşulları sağlanmazsa özgün komut korunur. İkinci aşamada çıktı değişirse işlem hata verir ve paket yayımlanmaz. `tavu verify` iki aşamanın medyanlarını, karşılaştırmalarını ve kararlarını ham ölçümlerden denetler.

## Dizi kopyalayan JavaScript örneği

[Örnek işlev](../example/rows.cjs) her eklemede bütün diziyi yeniden kopyalıyor. Tavu bu kalıbı tanıyınca yerel diziye `push` ile ekliyor. [Node.js](../benchmarks/confirm-node.json) için `MALLOC_ARENA_MAX=2`, [Bun](../benchmarks/confirm-bun.json) için `--smol` ile birlikte bu kaynak değişikliği seçildi. Kazanç bu özel döngü ve seçilen ayarların toplamına aittir. Ayarların katkısı bu deneyle ayrı ayrı belirlenemez.

Beş tekrarlı ilk seçimin ardından yapılan beş yeni ölçümün medyanları özgün → seçilen sürüm sırasındadır. İki girdi ve iki ortamda da beş eşleşmenin tamamında çalışma süresi ve örneklenen PSS düştü.

| Ortam | Kayıt | Süre (ms) | CPU (ms) | Tepe PSS (MiB) | Tepe RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| Node.js | 11.000 | 447,0 → 89,4 | 262,6 → 48,7 | 52,7 → 12,0 | 93,6 → 53,6 |
| Node.js | 16.000 | 2.417,5 → 94,5 | 1.235,9 → 50,3 | 85,3 → 13,3 | 125,1 → 53,9 |
| Bun | 11.000 | 397,6 → 19,3 | 257,6 → 14,5 | 50,9 → 7,9 | 62,4 → 19,9 |
| Bun | 16.000 | 963,1 → 31,0 | 501,6 → 16,0 | 59,2 → 8,9 | 68,6 → 19,9 |

Linux x86-64 makinesinde Node.js v24.22.1 iki, Bun 1.5.0 dört mantıksal işlemciye ayrıldı. Diğer yerel işler çalışıyordu. Her ortamı kendi özgün sürümüyle karşılaştırın. PSS paylaşılan sayfaları süreçler arasında böler. 10 ms arayla alınan örnekler kısa işlerde tepeyi kaçırabilir. Bu nedenle işletim sisteminin kaydettiği tepe RSS de gösteriliyor.

```bash
taskset -c 10-11 ./tavu optimize -o yeni-node --runs 5 --confirm-runs 5 --tree-ms 10 --cases example/rows-cases.json -- node example/rows.cjs
taskset -c 6-9 ./tavu optimize -o yeni-bun --runs 5 --confirm-runs 5 --tree-ms 10 --cases example/rows-cases.json -- bun example/rows.cjs
./tavu verify yeni-node
./tavu verify yeni-bun
```

İşlemci listelerini makinenize göre düzenleyin. Ön deneme sonucuna göre farklı birleşik adaylar seçilebilir.
