# Kaynak dönüşümü ve bellek ayarının ayrı etkileri

[Önceki ürün API’si deneyinde](products-stride.md) Bun tek eşzamanlı istekte daha fazla bellek kullandı. Bu turda aynı sunucuda dört komut denendi. Her karşılaştırmada hangi iki komutun kullanıldığını `latency-report` gösterir.

| Kısaltma | Kaynak | Bellek ayarı |
|---|---|---|
| Özgün | [Ürün API’si](../example/products.cjs) | Kapalı |
| Ayar | Özgün | Açık |
| Dönüşüm | İstenen kategori için satır üretimi ve sınırlı JSON önbelleği | Kapalı |
| Birlikte | Aynı dönüştürülmüş kopya | Açık |

Node.js v24.22.1 için `--optimize-for-size`, Bun 1.5.0 için `--smol` kullanıldı. Her ortamın dört komutu aynı Namespace 8×16 makinesinde çalıştı. İki ortam ayrı makinelerde ölçüldü. Her yük düzeyinde dört tur yapıldı. Komutlar her sırada bir kez çalıştı. Her koşu yeni sunucuda bir saniye ısınma ve beş saniye yük içerdi. İstemci HTTP durumunu ve gövdeyi kontrol etti. Sunucu 0–3 ve istemci 4–7 numaralı mantıksal işlemcilerde çalıştı.

Saniyedeki istek ve istek başına sunucu CPU süresi toplamlar üzerinden hesaplandı. Tepe PSS ve p99 gecikmesi dört koşunun medyanlarıdır. Eşzamanlılık 1 olduğunda istemci yanıt gelir gelmez yeni istek gönderir. Bu koşul seyrek istek alan veya boşta bekleyen bir sunucuyu temsil etmez.

## Bellek ölçümü

Sunucunun `smaps_rollup` dosyası yaklaşık 40 ms aralıkla okundu. Her koşuda en yüksek PSS değerinin görüldüğü örnekteki anonim, dosya destekli ve paylaşılan bellek ayrı kaydedildi. Bu bileşenler farklı zamanlardaki en yüksek değerlerden toplanmadı. `--json` çıktısındaki `median_paired_delta_kib` alanı her bileşen için aynı turdaki iki ölçümün farklarının medyanını verir. Bileşen medyanlarının toplamı, tepe PSS medyanları farkından ayrılabilir. `lower_pss_trials` adayın daha az tepe PSS kullandığı tur sayısıdır.

Dört tekrar küçük farkların kalıcı olduğunu göstermeye yetmez. Bu deney, dönüşümdeki önbellek ve satır üretiminin birbirinden bağımsız etkilerini ölçmez.

## Node.js

[13.197.678 doğrulanmış yanıt](../benchmarks/products-matrix-node.json) için yüzdeler soldaki komuttan sağdaki komuta geçişi gösterir. Son sütun PSS’nin azaldığı tur sayısıdır.

| Eşzamanlı istek | Karşılaştırma | İstek/sn | CPU/istek | Tepe PSS | p99 | PSS düştü |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Özgün → Ayar | +%2,03 | −%2,45 | +%1,00 | −%3,50 | 1/4 |
| 1 | Özgün → Dönüşüm | +%9,07 | −%11,59 | −%0,79 | −%5,59 | 2/4 |
| 1 | Özgün → Birlikte | +%7,26 | −%10,10 | −%2,07 | −%4,55 | 4/4 |
| 1 | Dönüşüm → Birlikte | −%1,66 | +%1,68 | −%1,30 | +%1,11 | 2/4 |
| 1 | Ayar → Birlikte | +%5,13 | −%7,85 | −%3,04 | −%1,09 | 3/4 |
| 16 | Özgün → Ayar | +%0,13 | +%0,32 | −%2,75 | −%3,78 | 4/4 |
| 16 | Özgün → Dönüşüm | +%63,74 | −%41,44 | +%0,50 | −%20,16 | 1/4 |
| 16 | Özgün → Birlikte | +%50,01 | −%35,33 | −%2,19 | −%18,84 | 4/4 |
| 16 | Dönüşüm → Birlikte | −%8,38 | +%10,42 | −%2,68 | +%1,65 | 4/4 |
| 16 | Ayar → Birlikte | +%49,81 | −%35,54 | +%0,57 | −%15,65 | 2/4 |
| 64 | Özgün → Ayar | −%0,72 | +%0,52 | −%8,53 | +%1,32 | 4/4 |
| 64 | Özgün → Dönüşüm | +%80,58 | −%45,06 | +%2,36 | −%26,13 | 0/4 |
| 64 | Özgün → Birlikte | +%69,07 | −%41,55 | −%6,48 | −%28,20 | 3/4 |
| 64 | Dönüşüm → Birlikte | −%6,38 | +%6,38 | −%8,64 | −%2,80 | 4/4 |
| 64 | Ayar → Birlikte | +%70,29 | −%41,85 | +%2,24 | −%29,13 | 1/4 |

64 eşzamanlı istekte yalnız dönüşümle hız %80,58 arttı, tepe PSS %2,36 yükseldi. Dönüştürülmüş kopyaya boyut ayarı eklemek hızı %6,38 düşürdü ve tepe PSS’yi %8,64 azalttı. Birleşik komut özgün komuta göre dört ölçütte de iyileşme gösterdi. 1 ve 16 eşzamanlı istekte birleşik komutun bellek kazancı %3’ün altında kaldı.

## Bun

[20.858.160 doğrulanmış yanıt](../benchmarks/products-matrix-bun.json) için yüzdeler soldaki komuttan sağdaki komuta geçişi gösterir. Son sütun PSS’nin azaldığı tur sayısıdır.

| Eşzamanlı istek | Karşılaştırma | İstek/sn | CPU/istek | Tepe PSS | p99 | PSS düştü |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Özgün → Ayar | −%0,85 | +%0,86 | −%2,66 | +%4,05 | 4/4 |
| 1 | Özgün → Dönüşüm | +%5,60 | −%9,87 | −%2,84 | −%9,12 | 4/4 |
| 1 | Özgün → Birlikte | +%3,77 | −%10,94 | −%0,26 | −%3,72 | 3/4 |
| 1 | Dönüşüm → Birlikte | −%1,74 | −%1,19 | +%2,65 | +%5,95 | 0/4 |
| 1 | Ayar → Birlikte | +%4,66 | −%11,69 | +%2,46 | −%7,47 | 0/4 |
| 16 | Özgün → Ayar | −%8,95 | +%12,88 | −%6,12 | +%17,28 | 4/4 |
| 16 | Özgün → Dönüşüm | +%9,66 | −%13,57 | −%0,58 | +%7,63 | 3/4 |
| 16 | Özgün → Birlikte | +%13,08 | −%14,65 | −%6,09 | +%3,78 | 4/4 |
| 16 | Dönüşüm → Birlikte | +%3,12 | −%1,25 | −%5,54 | −%3,58 | 4/4 |
| 16 | Ayar → Birlikte | +%24,20 | −%24,38 | +%0,03 | −%11,52 | 2/4 |
| 64 | Özgün → Ayar | −%10,90 | +%14,46 | −%15,02 | +%22,86 | 4/4 |
| 64 | Özgün → Dönüşüm | +%15,31 | −%16,77 | −%9,41 | +%5,40 | 4/4 |
| 64 | Özgün → Birlikte | +%20,17 | −%19,77 | −%13,70 | +%8,57 | 4/4 |
| 64 | Dönüşüm → Birlikte | +%4,22 | −%3,61 | −%4,73 | +%3,01 | 4/4 |
| 64 | Ayar → Birlikte | +%34,86 | −%29,91 | +%1,55 | −%11,63 | 1/4 |

Tek eşzamanlı istekte yalnız kaynak dönüşümü dört turun tamamında özgün komuttan daha az tepe PSS kullandı. Aynı dönüştürülmüş betiğe `--smol` eklenince dört turun hiçbirinde tepe PSS düşmedi. Medyan tepe PSS %2,65 arttı. Tur başına farkların medyanı anonim bellekte +1.868 KiB, dosya destekli bellekte +157 KiB ve paylaşılan bellekte sıfırdı. Özgün komutla birleşik komut arasındaki %0,26 azalma önceki koşulardaki artışın bu kez tekrar etmediğini gösteriyor.

16 ve 64 eşzamanlı istekte aynı bayrağı dönüştürülmüş betiğe eklemek dört turun tamamında tepe belleği azalttı. Birleşik komutun p99 gecikmesi ise özgün komuta göre sırasıyla %3,78 ve %8,57 arttı. Bu yüzden Tavu her iki adayı da ölçmeye devam ediyor. Bu rapor otomatik seçim eşiklerini değiştirmiyor.

## Tavu’nun aday hazırlama maliyeti

Tavu aynı girdiyi iki ayrı JavaScript sürecinde incelemek yerine tek bir süreçte ayrıştırıp iki kopya üretir. Her kopya ayrıca sözdizimi denetiminden geçer. İkinci kopya yazılamazsa ilk aday kullanılabilir. Mevcut dosyaların üzerine yazılmaz.

[Yerel ölçümde](../benchmarks/rewrite-pair.json) bir ısınma çiftinden sonra on çiftin çalışma sırası dönüşümlü değiştirildi. İki çalıştırıcının ürettiği iki dosya her tekrarda önceki sürümle bayt düzeyinde karşılaştırıldı.

| Çalıştırıcı | Hazırlık süresi, ms | Alt süreç CPU süresi, ms |
|---|---:|---:|
| Node.js | 244,00 → 130,23 | 159,83 → 84,18 |
| Bun | 132,84 → 99,58 | 96,46 → 57,94 |

Tabloda medyanlar gösteriliyor. Bu ölçüm JavaScript süreçlerinin başlatılmasını, girdinin incelenmesini, çıktıların hazırlanıp denetlenmesini ve yazılmasını kapsar. Tavu’nun tüm adaylar için yaptığı performans testleri bu sürelere dahil değildir. Yerel makinede başka işler de çalışıyordu.

## Yeniden çalıştırma

İlk iki komut arşivleri okur. Üçüncüsü yerel kopya üretimini karşılaştırır. Varsayılan olarak iki ayrı çağrıda da aynı güncel betiği kullanır. Kaydedilen ölçümde iki çağrı için `84ee591` sürümündeki betik `--previous` ile verildi. Son iki komut ayrı ücretli Namespace makineleri oluşturur.

```bash
./tavu latency-report benchmarks/products-matrix-node.json
./tavu latency-report benchmarks/products-matrix-bun.json --json
python3 scripts/bench_rewrite_pair.py
mkdir -p .work
scripts/namespace_gate.sh .work/yeni-node matrix-node
scripts/namespace_gate.sh .work/yeni-bun matrix-bun
```
