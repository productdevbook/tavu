# İsteklerden sonra sunucunun tuttuğu bellek

[Beş saatlik deneyde](uzun-deney.md) her koşu yeni bir sunucu başlatıyordu. Bu deneyde aynı süreç dört kez yük alıyor ve tur aralarında beş saniye boşta kalıyor. Amaç sunucunun çalışma sırasındaki tepe belleğini, son yanıtın ardından ölçülen belleği ve istek gelmediğinde tuttuğu belleği ayrı görmek.

[Ürün sunucusu](../example/products.cjs) ile Tavu’nun [sabit tablo dönüşümünü](products.md) kullanan kopyası karşılaştırıldı. Her iki çalışma ortamının ürettiği JavaScript kopyalarının aynı olduğu kontrol edildi. İlk deneylerde çalıştırıcılara ek bayrak verilmedi. Bu doğrudan deney otomatik seçim yapmaz.

## Yöntem

- Node.js ve Bun ayrı işlemci kümelerinde paralel çalıştı. Her ortamda sırasıyla özgün, dönüştürülmüş, dönüştürülmüş ve özgün sunucular başlatıldı. İlk iki ve son iki başlatma kendi içinde eşleştirildi. Her çiftte aynı sıra numarasındaki turlar karşılaştırıldı.
- Her sunucuda sekiz sınır kontrolü ve 2.048 ısınma isteği yapıldı. Sonra aynı süreçte dört tur boyunca her seferinde 16 eşzamanlı istemciyle 80.000 istek tamamlandı. Dönüş kodu ve yanıt gövdesi beklenenle karşılaştırıldı.
- Her yükten sonra beş saniye istek gönderilmedi. Sunucunun PSS değeri yük sırasında yaklaşık 20 ms aralıkla, beklerken saniyede bir okundu. Çöp toplama zorlanmadı.
- Hız, doğrulanmış isteklerin toplam etkin süreye bölünmesiyle hesaplandı. Bu süreye istemciyi başlatma ve tamamlanmasını algılama da dahildir. CPU, yalnız sunucunun etkin yükteki CPU süresidir. Bellek değerleri sekiz turun medyanlarıdır. Düşüş, her turun yük sonu ve bekleme sonu PSS farklarının medyanıdır.
- Paylaşılan sayfalar ve aynı makinedeki diğer işler PSS ile süreyi etkileyebilir. Aynı süreçteki dört tur birbirinden bağımsız değildir. Bu kısa deney bellek sızıntısı tanısı için yeterli değildir.

## Ayrı çalıştırıcı kopyalarıyla sonuçlar

[Node.js](../benchmarks/idle-node.json) ve [Bun](../benchmarks/idle-bun.json) deneyinde sürüm başına 640.000, toplamda 2.560.000 ölçüm isteğinin HTTP durumu ve yanıt gövdesi doğrulandı. Isınma ve sınır kontrolleri bu sayıya dahil değildir. Node.js v24.22.1 için 0, 1, 6, 7 ve Bun 1.5.0 için 2, 3, 8, 9 numaralı mantıksal işlemciler kullanıldı.

| Ortam | Betik | İstek/sn | CPU µs/istek | Tepe PSS (MiB) | Yük sonu (MiB) | Beş saniye sonra (MiB) |
|---|---|---:|---:|---:|---:|---:|
| Node.js | Özgün | 12559,25 | 54,17 | 70,59 | 70,58 | 70,59 |
| Node.js | Dönüştürülmüş | 16979,24 | 45,11 | 71,04 | 71,04 | 71,03 |
| Bun | Özgün | 14967,95 | 41,53 | 47,12 | 47,12 | 42,27 |
| Bun | Dönüştürülmüş | 18210,56 | 37,34 | 49,11 | 47,49 | 43,00 |

Dönüşümle saniyedeki istek sayısı Node.js’te %35,2 ve Bun’da %21,7 arttı. İstek başına CPU süresi sırasıyla %16,7 ve %10,1 düştü. Beş saniye sonra medyan PSS Node.js’te 0,44 MiB, Bun’da 0,73 MiB daha yüksekti. Bu deneyde boşta RAM tasarrufu doğrulanmadı.

Node.js’te sekiz eşleşmenin hiçbirinde adayın bekleme sonu PSS değeri daha düşük çıkmadı. Bun’da üç eşleşmede daha düşüktü. Bun’daki iki eşleşmede ayrıca süre ve tepe PSS düştü, CPU süresi artmadı.

## Bellek paylaşımının etkisi

İlk deneyde [kurulu Node.js](../benchmarks/idle-node-shared.json) ve [kurulu Bun](../benchmarks/idle-bun-shared.json) kullanıldı. Ölçüm sırasında başka testler de aynı çalıştırıcılara erişti. Özellikle Bun’ın bir bekleme döneminde son iki örnek 26,5 ve 39,9 MiB çıktı. PSS, paylaşılan sayfaların maliyetini süreçlere böldüğünden bu farkın tamamını uygulamaya bağlayamayız.

İkinci deney için iki çalıştırıcı ayrı dosyalara kopyalandı. Kopyalar yalnızca deney için kullanıldı. Betik bu kopyaları deney sonunda temizler. İşletim sisteminin paylaşılan kitaplıkları ve makinedeki diğer işler hâlâ sonuçları etkileyebilir. İki deneyin mutlak bellek değerleri birleştirilmedi.

## Düşük bellek ayarıyla birlikte dönüşüm

Aynı yöntemi ve ayrı çalıştırıcı kopyalarını kullanarak 2.560.000 ölçüm isteği daha doğruladık. Özgün betiğin ayarları değişmedi. Dönüştürülmüş kopyaya [Node.js’te](../benchmarks/idle-node-low.json) `--optimize-for-size`, [Bun’da](../benchmarks/idle-bun-low.json) `--smol` ekledik. Sunucu betiklerinin ve yük aracının SHA-256 değerleri önceki deneyle aynıydı.

| Ortam | Betik ve ayar | İstek/sn | CPU µs/istek | Tepe PSS (MiB) | Yük sonu (MiB) | Beş saniye sonra (MiB) |
|---|---|---:|---:|---:|---:|---:|
| Node.js | Özgün | 10953,99 | 55,88 | 68,70 | 68,47 | 68,47 |
| Node.js | Dönüşüm ve `--optimize-for-size` | 14585,13 | 50,94 | 66,72 | 66,42 | 66,42 |
| Bun | Özgün | 12197,38 | 42,36 | 47,86 | 47,21 | 40,81 |
| Bun | Dönüşüm ve `--smol` | 17519,71 | 37,50 | 47,10 | 46,30 | 42,23 |

Node.js’te saniyedeki istek sayısı %33,1 arttı. İstek başına CPU süresi %8,8, medyan tepe PSS %2,9 ve bekleme sonu PSS %3,0 azaldı. Sekiz eşleşmenin tamamında bekleme sonu PSS düştü. Altısında dört ölçüt birlikte iyileşti veya CPU aynı kaldı. Adayın iki sürecinde ilk beklemeden son beklemeye bellek 3,20 ve 3,21 MiB arttı. Daha uzun sürelerde farkın korunup korunmadığı açık.

Bun’da saniyedeki istek sayısı %43,6 arttı. İstek başına CPU süresi %11,5 ve medyan tepe PSS %1,6 düştü. Bekleme sonu PSS %3,5 arttı. Sekiz eşleşmenin hiçbirinde aday bekleme sonunda daha az bellek kullanmadı.

Yüzdeler her ortamın bu deneydeki özgün betiğine göredir. Diğer testler de aynı makinede çalıştığı için deneyler arasındaki farkı yalnızca bayrağa bağlayamayız. Tavu `static-table-json` dönüşümünde `source+v8-small` adayını da sınar. `--no-combine` bu denemeyi kapatır. Bu tablonun sonuçları otomatik seçimi belirlemez.

## Raporun okunması

`idle-report` aynı süreçteki ilk ve son bekleme değerleri arasındaki farkı her sunucu için ayrı hesaplar. `--json` çıktısındaki `idle_shift_mib` bu iki farkı, `idle_curve_mib` ise her bekleme saniyesindeki PSS medyanını verir. Negatif düşüş, belleğin arttığını gösterir.

`joint_wins` yalnızca adayın süresi, tepe PSS ve bekleme sonu PSS değerleri daha düşükken CPU süresinin de artmadığı eşleşmeleri sayar. Sayaç karar amaçlı bir eşik uygulamaz.

## Yeniden çalıştırma

```bash
./tavu idle-report benchmarks/idle-node.json
./tavu idle-report benchmarks/idle-bun.json --json
NODE_CPUS=0,1,6,7 BUN_CPUS=2,3,8,9 scripts/bench_idle.sh yeni-deney
```

İlk iki komut arşivdeki ölçümleri çevrimdışı okur. Son komut Go, Node.js, Bun, Python ve Linux taskset ile yeni bir deney başlatır. İşlemci listelerini makinenize göre düzenleyin. Daha kısa bir işlev kontrolü için son komuta `--count 128 --cycles 2 --idle 1` eklenebilir. Bu kontrolün süreleri performans kıyasına uygun değildir.


Düşük bellek ayarlarını denemek ve arşivdeki sonuçları okumak için şu komutları kullanın.

```bash
scripts/bench_idle.sh yeni-deney-dusuk --low-memory
./tavu idle-report benchmarks/idle-node-low.json
./tavu idle-report benchmarks/idle-bun-low.json
```
