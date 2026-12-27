# Tavu 2 geliştirme günlüğü

## 2.0.0-dev.1 · Sürekli yükte seçim doğrulaması

Önceki API deneyinde sabit sayıda istekte daha az bellek kullanan bir aday sürekli yükte daha fazla bellek kullandı. Yeni ikinci aşama, yalnızca ilk seçimi geçen adayı özgün komutla tekrar karşılaştırır.

```bash
out=$(mktemp -d)
TAVU=./tavu TAVU_SUSTAIN_SECONDS=10 scripts/tune_api.sh "$out"
```

Kendi sunucunuzda `optimize --probe` komutuna `--sustain-seconds 10` ekleyin. İsteğe bağlı `--sustain-cases` dosyası her yük için bir argüman dizisi içerir. Örneğin `[["-route","batch"]]`. Dosya yoksa argümansız tek yük kullanılır. Tavu bu argümanların sonuna `-duration 10s` ekler. Sabit iş miktarıyla yapılan ilk ölçümün çıktı doğrulaması aynen sürer. Zamanlı modda istemci her yanıtı doğrulamalı, yalnızca `{"ok":1234,"errors":0,"seconds":10.002}` biçiminde tek JSON yazmalı ve hata akışını boş bırakmalıdır.

- Her girdi için özgün komut ve aday, sıraları dönüşümlü olarak `--runs` defa çalışır. İstek başına süre ve tepe PSS medyanı en az %3 düşmelidir. İstek başına sunucu CPU maliyeti artmamalıdır. Eşleşen turların en az üçte ikisinde süre ve PSS birlikte düşmelidir.
- Sunucunun CPU süresi ve tepe PSS ölçümü açılışı da kapsar. İstemcinin süre bildirimi dışarıdan gözlenen süreyle denetlenir. İstemcinin kendi yanıt doğrulamasını doğru uyguladığı varsayılır.
- İstemci hata bildirirse, ölçüm tutarsızsa veya eşikler geçilemezse özgün komut korunur. İkinci aşamada diğer adaylar denenmez. Denetim istenmezse ilk aşamanın kararı geçerlidir.
- `report.json` içindeki `sustained` alanı ayrı ölçümleri kaydeder. `verify` kararı tekrar hesaplar. HTML raporu sabit iş miktarıyla sabit süreli deneyi ayrı gösterir.

## Dayanıklılık deneyi

`scripts/soak_api.py` girdi dizininde `load` istemcisini, `products.cjs`, `server.cjs` ve Tavu tarafından üretilen `optimized.cjs` dosyalarını bekler. `--until` Unix zamanı cinsinden bitiş sınırıdır. 30, 90 ve 180 saniyelik yüklerde dokuz komutu sırayla dener, her koşuyu `trials.jsonl` dosyasına kaydeder. Isınma süresi 2 saniyedir. Sunucu CPU zamanı ısınmadan sonra başlar. PSS yaklaşık 250 ms aralıkla örneklenir, eğri için her 20 örnekten biri kaydedilir. Bu verileri farklı CPU sınırlarıyla alınmış [Namespace sonuçlarıyla](api-namespace.md) doğrudan karşılaştırmayın.

## 2.0.0-dev.2 · Uzun deney raporu

`./tavu soak-report DIZIN/trials.jsonl` tamamlanmış blokları süreye ve komuta göre özetler. `--json` makine tarafından okunabilen çıktı verir. Dokuz koşunun biri eksikse blok gösterge hesaplarına girmez. Aynı blokta yinelenen komut, hatalı istek, geçersiz süre veya tutarsız bellek değeri raporu durdurur. Hata satır numarasını içerir.

İstek hızı toplam başarı sayısının toplam süreye bölümüdür. CPU maliyeti istek başına mikrosaniye olarak hesaplanır. Tepe PSS ve son PSS ile ısınma sonrası ilk PSS arasındaki fark ayrı ayrı medyanla özetlenir. Pozitif fark tek başına bellek sızıntısı kanıtı değildir.

## 2.0.0-dev.3 · Sürekli yükte yedek adaylar

`--sustain-seconds 5 --sustain-limit 2` ilk aşamada bütün girdilerde eşikleri geçen en fazla iki adayı puan sırasıyla dener. Varsayılan sınır birdir. İlk başarıda durur. Özgün komutun yük testi başarısız olursa karşılaştırma dayanağı kalmadığından başka aday denenmez. Her aday için özgün komut yeniden ölçülür. İlk aşamada elenmiş sürümler geri alınmaz.

`report.json` içinde son deneme `sustained` alanında, önceki denemeler `sustain_policy.prior` altında bulunur. `verify` ilk sıralamayı, denemelerin sırasını ve durma koşullarını doğrular. Önceki sürümlerin tek aşamalı ve tek adaylı paketleri de okunur.

### Namespace üzerinde tekrarlama

```bash
TAVU_PREPARE_ONLY=1 scripts/namespace_gate.sh .work/dosya-kontrolu
scripts/namespace_gate.sh .work/uzak-deney
```

Her komuta yeni bir çıktı dizini verin. İlk komut yalnızca yerel hazırlık yapar. İkinci komut ücretli bir Namespace 8x16 makinesi açar. Süre sınırı dokuz dakikadır. Betik çalışmayı bitirdiğinde kendi makinesini kapatır. Kimliği doğrulanmış `nsc`, Go, Linux x86-64 için Node.js, Bun ve güncel `dist/tavu-linux` paketi gerekir. Betik yalnız test sunucusunu, programları, test istemcisini, yük ayarlarını, dosya özetlerini ve komut dosyasını aktarır. Raporlar çıktı dizinindeki `reports.tgz` arşivine indirilir.

### Dizi kopyalama deneyi

[Namespace ham verilerinde](../benchmarks/sustained-namespace.json) her ortamda ilk aday beş eşleşmiş turun beşinde de hız ve bellek ölçütlerini birlikte geçti. Sabit iş miktarı 300 istek, ayrılmış kontrol 37 istek, ikinci aşama her sürüm için beş kez beş saniyeydi. Aday sınırı ikiydi. İlk aday geçtiği için yedek adaya gerek kalmadı.

| Ortam | Ayar | Medyan istek/sn | Tepe PSS medyanı (MiB) | CPU (µs/istek) |
|---|---|---:|---:|---:|
| Node.js | Özgün | 858,6 | 128,05 | 1.206,30 |
| Node.js | Kaynak ve trim | 39.105,4 | 75,83 | 26,39 |
| Bun | Özgün | 488,5 | 68,94 | 3.628,59 |
| Bun | Kaynak ve --smol | 45.639,9 | 63,68 | 32,50 |

Bu ölçümde Node.js 24.22.1 ve Bun 1.5.0 ile aynı yapay dizi kopyalama örneği çalıştı. Her koşu yeni sunucuyla başlar ve 200 ms sonra istemci devreye girer. Sunucu CPU maliyeti açılış giderini içerir. Önceki bağımsız yük testinde ayrı ısınma koşusu ve farklı işlemci dağılımı kullanılmıştı. Farklı deneylerden hız oranları türetmeyin.

## 2.0.0-dev.4 · Yavaş HTTP yanıtları

`scripts/tune_api.sh` ile istemciyi ve sonuç paketlerini hazırladıktan sonra `python3 scripts/bench_api.py DIZIN --latency` komutuyla gecikmeyi ölçebilirsiniz. Daha önce oluşturduğunuz bir deney dizininde bu seçenek için Go istemcisini güncellemeniz gerekir. Mevcut `results.json` dosyasını korumak için yeni deney dizini kullanın.

Başarılı isteklerin süresi HTTP isteğinden hemen önce başlar ve gövde doğrulandıktan sonra biter. Sonuçta p50, p95 ve p99 ile en yavaş yanıt mikrosaniye cinsinden yer alır. Örneğin p95, başarılı isteklerin en az %95’ini kapsayan süre üst sınırıdır. İstemci ilk milisaniyede mikrosaniyeye yukarı yuvarlar. Daha uzun sürelerde aralık genişliği en fazla %1'dir. Her işçi kendi sabit boyutlu sayacını tutar. Koşuların özeti yüzdeliklerin medyanını verir. Bu değerler birleştirilmiş tüm isteklerin yüzdelikleri olarak okunmamalıdır.

Yerel işlev kontrolünde iki ortamda toplam 145.020 başarılı yanıt ölçüldü. Diğer deneylerle aynı makineyi kullandığı için bu kontrol hız karşılaştırması olarak değerlendirilmedi.

## 2.0.0-dev.4 · Uzun deneyde PSS değişkenliği ve eğimi

`soak-report`, tamamlanmış bloklarda aynı süre ve komuta ait tekrarların tepe PSS ve süreç içi PSS farkı için medyan mutlak sapmayı (MAD) artık ayrı gösterir. En az iki farklı başlangıç zamanı varsa son PSS değerlerine doğrusal eğim uydurur ve sonucu MiB/saat olarak raporlar. Tek koşudan veya aynı zaman damgalı koşulardan eğim üretmez. JSON çıktısında değer `null` olur.

Hesaplara eksik bloklar katılmaz. Her dayanıklılık koşusu yeni bir sunucu başlattığı için koşular arası pozitif eğim tek başına süreç içi bellek sızıntısı kanıtı değildir. Değişen sistem koşullarını veya deney sırasını da yansıtabilir. Süreç içindeki büyüme için PSS farkı, tekrar kararlılığı için MAD ve koşular arası yön için eğim birlikte değerlendirilmelidir.

## 2.0.0-dev.5 · API yol sınırları

Dizi API’si yol bileşenini yalnız ondalık pozitif tamsayı olarak kabul eder. Böylece JavaScript `Number()` dönüşümünün daha önce 16 saydığı `/0x10` ve başında sıfır bulunan `/01` artık 400 döndürür.

Node.js üzerinde özgün ve güvenli kaynak dönüşümünden geçmiş sunucu; geçerli `/1` yanıtının yanında alt/üst sınırlar, kesir, işaretli sayı, başında sıfır, onaltılık sayı ve bozuk yollarla ayrı ayrı sınandı. Ürün API’sinde katı yol eşleşmesi, sorgu eki ve POST hata yanıtı da kontrol edildi. Bunlar doğruluk regresyon testleridir; performans seçimine katılmaz ve seçim eşikleri değişmedi.

## 2.0.0-dev.6 · HTTP sözleşmesi ve eşzamanlılık

Derlenmiş Go istemcisi `-n 37 -boundaries` modunda önce yükten ayrı olarak ürün API’sinde sekiz, dizi API’sinde on bir istek gönderir. HTTP yöntemi ve yol için beklenen durum kodu ile gövdeyi denetler. Yanlış veya beklenenden uzun içerik testi durdurur. 37 normal istek ayrı sayılır. Bu ek kontroller yalnız doğrulamaya ayrılmış girdilerde kullanılır. Ölçülen sabit iş sayısını veya zamanlı testleri değiştirmez.

`scripts/bench_api.py --concurrency` ve Go istemcisinin `-concurrency` seçeneği 1–256 arası paralel istek kabul eder. Varsayılan 16’dır. `scripts/namespace_gate.sh .work/yeni-gecikme latency` ürün API’sini 1, 16 ve 64 eşzamanlı istekle, her ayar için dört kez ölçer. Node.js ve Bun özgün ayarlarıyla ve ayrı bellek seçenekleriyle çalışır. İstemci p50, p95, p99 ve en yüksek gecikmeyi mikrosaniye cinsinden kaydeder. Bu işlem süreli bir Namespace makinesi açar.

## 2.0.0-dev.7 · Python range toplamlarında ara kopyayı kaldırma

Tek dönüş deyiminden oluşan bir işlevde `sum(list(range(...)))` ve `sum(tuple(range(...)))` ifadeleri için `sum(range(...))` adayını üretir. Sayılar aynı sırayla toplanır. Kural bir, iki veya üç basit aralık argümanıyla sınırlıdır. Kodda yerleşik işlevlerin adlarına bağlama yapılmışsa ilgili dönüşüm atlanır. Dinamik olarak değiştirilen yerleşik işlevler ve bellek yetersizliğinde ortaya çıkan istisnalar için davranış eşitliği garanti edilmez.

[Yerel ölçüm](../benchmarks/range-sum-python.json) beş tekrar ve iki ayrı doğrulama girdisi içerir. [Örnek işlev](../example/range_sum.py) bir milyon tamsayıyı artan sırada toplarken medyan süre 99,3 ms’den 42,4 ms’ye, tepe RSS medyanı 48,4 MiB’den 10,1 MiB’ye indi. İkinci girdi 3.000.000’dan başlayıp ikişer azalan 1,5 milyon tamsayıydı. Medyan süre 109,7 ms’den 57,2 ms’ye, tepe RSS medyanı 67,6 MiB’den 10,1 MiB’ye indi. Deney diğer işlerin de çalıştığı makinede iki mantıksal işlemciye bağlandı. Sonuçlar bu örneğe özgüdür.

```bash
out=$(mktemp -d)
echo '[["0","1000000","1"],["3000000","0","-2"]]' > "$out/cases.json"
echo '[["3","3","1"],["-7","20","3"]]' > "$out/check.json"
taskset -c 2,3 ./tavu optimize --runs 5 --cases "$out/cases.json" --verify-cases "$out/check.json" -o "$out/result" -- python3 example/range_sum.py
./tavu verify "$out/result"
```

## 2.0.0-dev.8 · Yavaş yanıtları seçimde koruma

`--sustain-seconds 5 --sustain-latency` ile istemciye `-latency` de iletilir. İstemci JSON sonucundaki `latency_us` nesnesi pozitif tamsayı olarak p50, p95, p99 ve max alanlarını artan veya eşit sırada vermelidir. Süreler mikrosaniye cinsindendir. Hız, CPU ve PSS koşulları sağlansa bile herhangi bir girdide p95 ya da p99 medyanı özgün sürümden yüksekse aday elenir. Bozuk verilerle optimizasyon uygulanmaz. Ölçüm gürültüsü küçük farklarda seçimi etkileyebilir. Varsayılan istemci protokolü değişmedi.

```bash
TAVU=./tavu TAVU_SUSTAIN_SECONDS=5 TAVU_SUSTAIN_LATENCY=1 scripts/tune_api.sh "$(mktemp -d)"
```

[Namespace gecikme deneyi](gecikme.md) farklı ayarların yükle birlikte nasıl değiştiğini gösterir. Bu deneyde ayarlar doğrudan çalıştırıldı. Otomatik seçim kararı ayrı bir işlemdir.

## 2.0.0-dev.9 · Sabit tablolarda JSON yanıtını yeniden kullanma

`static-table-json` kuralı sınırlı bir önbellekle tekrarlanan filtreleme ve JSON üretimini azaltır. [Ürün API’si deneyinde](products.md) yüksek yükte iki ortam hızlandı. Otomatik seçim tüm yükler için yeterli bellek kazancı doğrulayamadı. `scripts/check_latency.py` hem bu deneyin hem önceki gecikme deneyinin ham ölçümlerini denetler.

## 2.0.0-dev.10 · Derlenmiş programlarda dosya boyutu

`compact` dağıtım kopyasının ELF başlıklarını ve segmentlerini denetler. [Karşılaştırmada](compact.md) Node.js dosyası %14,325 küçüldü. Performans seçim koşulları değişmedi.

## 2.0.0-dev.11 · Go programlarında RAM ve CPU ölçümü

ELF bölüm adlarından Go çalışma ortamı tanınır. `GOMAXPROCS` ve `GOGC` adayları otomatik karşılaştırılır. [Go araçlarıyla yapılan deneyler](go.md) metin çıktısı ve nesne dosyası üreten iki farklı programı kapsar.

## 2.0.0-dev.12 · Seçilen adayı yeniden ölçme

`--confirm-runs` ile normal komutlar ve dosya üreten işler [ikinci ölçümden](dogrulama.md) geçebilir. [Go deneyinde](go.md) paralellik sınırları çöp toplama ayarıyla birlikte denendi. HTML seçim gerekçesinde aday adı yerine p99 alanının görünmesi düzeltildi.

## 2.0.0-dev.13 · Range üreteçlerinde ara listeyi kaldırma

Tek dönüş deyimindeki `sum([ifade for i in range(...)])` kalıbı, tek bir filtresiz ve eşzamansız olmayan üreteçte, bir ila üç `range` argümanı için `sum(ifade for i in range(...))` adayına dönüştürülür. İfade yalnız tamsayı sabitleri, sayaç ve tamsayı işlemlerinden oluşmalıdır. `sum` veya `range` adı bağlanmışsa dönüşüm yapılmaz. Öğeler aynı sırayla üretilip toplanır; liste oluşturma kaynaklı bellek yetersizliği davranışı eşdeğerlik kapsamı dışındadır.

[Yedi tekrarlı yerel ölçümde](../benchmarks/range-comprehension-python.json) bir milyon öğeli artan aralıkta medyan süre 195,0 ms’den 155,9 ms’ye, tepe RSS 44,1 MiB’den 5,9 MiB’ye indi. Bir buçuk milyon öğeli azalan aralıkta süre 254,7 ms’den 203,4 ms’ye, tepe RSS 63,2 MiB’den 5,9 MiB’ye indi. Kaynak adayı hız ve bellek koşullarını iki girdide de eşleşmiş turların 7/7’sinde birlikte geçti. İki küçük doğrulama girdisinin çıktıları da eşleşti. Bu sonuçlar bu makineye ve örneğe özgüdür.

## 2.0.0-dev.14 · Go araç zincirini küçültme

`compact` bölüm tablosu başta bulunan belirli Go ELF dosyalarını da işler. [Go araç zinciri deneyinde](compact.md) on aracın toplam boyutu %6,96 azaldı ve iki temiz derlemede aynı çalıştırılabilir dosya üretildi.

## 2.0.0-dev.15 · JavaScript kayıt dizilerinde JSON kopyasını kaldırma

`owned-json` kuralı, başka yerde kullanılmayan yeni bir dizideki alanların değerlerini kontrol eder. [İki aşamalı deneyde](json-kopya.md) Node.js kaynak adayı iki girdide de seçimi geçti. Bun için küçük girdide yeterli sayıda eşleşme sağlanamadı.

## 2.0.0-dev.16 · Gecikmeyi eşleşmiş turlarda koruma

`--sustain-latency`, p95 ve p99 medyanlarının artmamasına ek olarak her iki yüzdelik için eşleşmiş turların en az üçte ikisinde adayın özgün komuttan yavaş olmamasını ister. Hız ve bellek için kullanılan eşleşmiş tur ilkesi böylece uzun kuyruk gecikmesine de uygulanır. Koşul sıkılaştırıldı; süre, bellek ve CPU seçim eşikleri değişmedi.

Yeni raporlar `latency_pairs` politikasını ve her yüzdelik için eşleşme sayısını kaydeder. `verify` bunları ham örneklerden yeniden hesaplar. Alanı içermeyen eski raporlar önceki medyan kuralıyla doğrulanmaya devam eder. Birim kontrolünde p95/p99 medyanı iyileşirken yalnız 3/5 eşleşmeyi geçen aday artık elendi.

[Ürün API’sinin mevcut beş tekrarlı kaydında](../benchmarks/products-selection.json) Bun adayının orta yük p95 değeri yalnız 2/5 eşleşmede iyileşti; medyan da arttığı için özgün komutu koruyan eski karar değişmedi. Düşük ve yüksek yüklerde p95 eşleşmeleri sırasıyla 4/5 ve 5/5, p99 eşleşmeleri 3/5, 4/5 ve 5/5 oldu. Bu yeniden değerlendirme yeni bir hız veya bellek kazancı iddiası değildir.

## 2.0.0-dev.17 · PSS örnekleme aralığını sabitleme

Sunucu PSS örneklemesi bir sonraki zamanı artık önceki planlanan zamandan ilerletir. Önceki hesap, `/proc` üzerinden süreç ağacını okuma süresini her aralığa ekliyordu; örneğin istenen 25 ms aralık, okuma maliyeti kadar sistematik olarak uzuyordu. Okuma aralıktan kısa sürerse yeni hesap bu maliyeti kadansa eklemez. Okuma aralığı aşarsa arka arkaya örneklerle sunucuyu zorlamamak için bitişten sonra tam bir aralık bekler.

Saf zamanlama kontrolü, 25 ms aralık ve 6 ms okuma için sonraki hedefi 10,025 saniyede tuttu; 30 ms süren taşmada hedefi 10,055 saniyeye aldı. Sürekli yük, PSS tepe seçimi ve seçim eşikleri değişmedi. Bu değişiklik bir hız veya bellek kazancı iddiası değil, örnekleme sıklığının doğruluğuna yöneliktir.

## 2.0.0-dev.18 · İkinci ölçümde sıradaki adayı deneme

`--confirm-limit` ile ilk seçimi geçen adaylar [ayrı ayrı doğrulanabilir](dogrulama.md). Varsayılan sınır bir adaydır. [Beş saatlik API deneyinin](uzun-deney.md) ham verileri arşivlendi. `soak-report` toplam doğru yanıtları ve karşılaştırmaya giren yanıtları ayrı gösterir.

## 2.0.0-dev.19 · Aynı süreçte yük ve bekleme ölçümü

`idle-report` tekrarlı isteklerden sonra sunucunun tuttuğu belleği ve yük başına CPU maliyetini raporlar. [Ürün API’si deneyi](bosta-bellek.md) sunucu yeniden başlatılmadan dört yük ve bekleme döngüsünü karşılaştırır.

## 2.0.0-dev.20 · Sabit tablo dönüşümüyle düşük bellek ayarları

Tavu Node.js’te sabit tablo dönüşümüyle V8 boyut ayarını birlikte deneyebilir. [Ürün API’si ölçümünde](bosta-bellek.md) iki ortamda da hız arttı ve istek başına CPU süresi düştü. Bekleme sonunda Node.js daha az, Bun daha fazla bellek kullandı. [Tavu Sekmeler](chrome-v2.md) taranacak sekmeleri Chrome sorgusunda daraltıyor ve sıralı adaylarda imleci ikili aramayla buluyor.

## 2.0.0-dev.21 · Yük düzeyine göre CPU ve gecikme

`latency-report` dört tekrarlı API deneylerinde ham veriden hız, tepe PSS, istek başına CPU ve p99 gecikme farklarını hesaplar. [Üç yük düzeyinde yapılan deney](products-low.md) ile otomatik seçim ayrı makinelerde çalıştı. HTML seçim gerekçesi %3 sınırının hemen altındaki kazançları daha hassas gösteriyor. [Chrome deneyinde](chrome-v2.md) sekmelerin süreç paylaşımı da ölçüldü.

## 2.0.0-dev.22 · Kategoriye göre satır üretimi

Tavu sabit sayısal tabloyu satır numarasının bölümünden kalana göre filtreleyen programlarda yalnızca istenen grubu üretebilir. [Ürün API’si deneylerinde](products-stride.md) özgün komut ve önceki önbellek ayrı ayrı referans alındı. [Chrome deneyine](chrome-v2.md) sekmeleri denetleyen ve boşaltmayan üçüncü bir profil eklendi.

## 2.0.0-dev.23 · Tek ayrıştırmayla iki JavaScript adayı

Aynı tablonun iki kaynak kopyası tek JavaScript sürecinde hazırlanır. [Dört komutlu deney](products-matrix.md) kaynak dönüşümünü ve çalıştırıcı ayarını ayrı ayrı ölçer. Tepe PSS anındaki anonim ve dosya destekli bellek de kaydedilir. [Tavu Sekmeler](chrome-v2.md) aynı taramada her köken için izin sorgusunu bir kez yapar.

## 2.0.0-dev.24 · Üreteçlerin ara listelerini kaldırma

Tek dönüş deyimindeki `sum(list(ifade for i in range(...)))` ve `sum(tuple(ifade for i in range(...)))` kalıpları, ara liste veya demet oluşturmadan doğrudan üreteci toplar. İfade yalnız sayaç, tamsayı sabitleri ve mevcut güvenli tamsayı işlemleriyle sınırlıdır; filtreli, iç içe veya eşzamansız üreteçler reddedilir. `sum`, `range` ya da kullanılan kapsayıcı adı bağlanmışsa dönüşüm yapılmaz. Öğeler aynı sırayla üretilip toplanır; ara kapsayıcıya özgü bellek yetersizliği davranışı eşdeğerlik kapsamı dışındadır.

[Yedi tekrarlı yerel ölçümde](../benchmarks/generator-sum-python.json) bir milyon öğeli örneğin medyan duvar süresi 114,128 ms'den 86,436 ms'ye, CPU süresi 113,149 ms'den 86,128 ms'ye ve tepe RSS değeri 44,1 MiB'den 7,9 MiB'ye indi. Aday yedi eşleşmenin tamamında daha hızlıydı ve her çıktısı özgün programla bayt düzeyinde eşleşti. Ölçüm aynı makinede iki mantıksal işlemciye bağlandı; sonuçlar bu örneğe ve Python 3.11.8'e özgüdür.

## Açık çalışmalar

1. Ürün API’sinde tek eşzamanlı istekte önbellek maliyetini azaltan bir aday geliştir.
2. Tek süreçteki bellek değişimini daha uzun yük ve bekleme aralıklarında tekrarla.
3. Node.js ve Bun dışındaki çalışma ortamlarında ölçümlü adaylar geliştir.

