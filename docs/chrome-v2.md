# Tavu Sekmeler 0.2.1

## 0.2.1 · Site izinlerini yeniden denetleme

Uzantı yalnızca tam HTTP ve HTTPS kökenlerini kabul eder. Joker karakter içeren sunucu adları izin listesine alınmaz. Chrome’un site izin deseni portları ayırmadığı için sayfa denetimi önce etkin belgenin protokolünü, sunucu adını ve portunu seçilen kökenle karşılaştırır. Örneğin `https://example.test` için izin verilmiş bir sekme denetim sırasında `https://example.test:8080` adresine giderse belge içeriği okunmaz. Site listesi veya koruma ayarı değiştiğinde ya da izin kaldırıldığında devam eden tarama eski tercihle yeni boşaltma başlatmaz.

Sekme seçimi gizli ve kullanılamayan sekmeleri URL çözümlemesinden önce eler. Yüz uygun sekmeden en yeni altısının korunduğu benzetimde URL alanı önceki sürümde 194, güncel seçimde 100 defa okundu. Her ikisi de aynı 94 adayı üretti. Bu ölçüm yalnız seçim aşamasındaki erişimleri sayar. Hız veya RAM tasarrufu ölçümü değildir.

0.2.1 değişiklikleri taklit sekmeler ve belge nesneleriyle sınandı. Yeni sorgunun gerçek Chrome deneyi aşağıda ayrıca belirtilmiştir. Önceki ölçümler 0.2.0 sürümüne aittir.

## Sekme seçimi

Onaylanan sitelerde yüklü ve tamamlanmış arka plan sekmelerinin en son kullanılan altısı varsayılan olarak ayrılır. Aynı erişim zamanına sahip sekmelerin sırası kimlik ile belirlenir. Yüksek kimlik öncelikli korunur. Kullanıcı bu sayıyı ayarlayabilir. Daha eski bir sayfadaki form, sabitlenmiş sekme veya ses oynatma durumu bu ayrılmış gruptan sayfa boşaltılmasına yol açmaz.

Her alarmda en fazla 12 aday incelenir ve en fazla dört sekme bellekten çıkarılır. Sınır, pahalı sayfa denetimlerine uygulanır. Sekme listesini alma ve sıralama maliyeti sekme sayısıyla büyür. Önceki sürüm dört başarılı boşaltma gerçekleşene kadar bütün adayları inceleyebiliyordu. Örneğin 1.000 form sayfasını denetlemek tek alarmda 1.000 betik çalıştırmayı gerektirebiliyordu.

Chrome sorgusu etkin, boşaltılmış ve henüz yüklenmekte olan sekmeleri dışarıda bırakır. Sabitlenmiş ve ses çalan sayfalar en son kullanılanlar arasında yer alabildiği için sonuçta tutulur. Seçici, sıraladığı özel dizinin başına uygun adayları yazar. Böylece en yeni sekmeleri ayırmak ve uygun adayları süzmek için iki ek dizi oluşturmaz.

Sıranın devamı `chrome.storage.session` içinde son incelenen sekmenin sayısal kimliği ve erişim zamanı ile tutulur. Sayfa içeriği veya adresi bu kayda girmez. Aynı sırada kalan 1.000 adayın tamamı, boşaltma yapılamadığında 84 alarmda taranır. Bu sınır çok sayıda korunmuş sayfanın bulunduğu durumlarda uygun bir sekmenin boşaltılmasını geciktirebilir.

Sıradaki adayı bulmak için sıralı listede ikili arama yapılır. Aynı erişim zamanına sahip 10.000 yapay adayda, son incelenen kimlik 9.997 iken `a0ba9c6` sürümünde 9.999, ikili aramada 13 erişim zamanı okundu. İkisi de 9.998 ve 9.999 kimlikli sekmelerden sonra listenin başındaki 10 sekmeyi seçti. Bu sayılar yalnızca imleç aramasına aittir. Tarayıcının toplam işlemci veya bellek kullanımındaki değişimi göstermez.

İçerik kontrolünden sonra sekmenin durumu, URL’si, erişim zamanı ve site tercihi yeniden denetlenir. Bu kontroller sayfa içindeki bütün kaydedilmemiş verileri tanıyamaz. Uzantı yalnızca kullanıcı tarafından seçilen okuma sitelerinde kullanılmalıdır.

## Testleri tekrarlama

```bash
node --test tests/policy.test.mjs tests/chrome_worker.test.mjs
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/tavu-tabs-24.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --require-discard
```

Her koşu iki ayrı geçici profilde yalnız yerel sunucuya bağlanır. Test uzantısına geri döngü adresi için izin verilir. Formun ilk değeri sayfa yüklenirken rastgele oluşturulur, böylece sayfa yeniden açıldığında aynı sabit değerin doğru sonuç gibi görünmesi önlenir. Test rastgele değeri kayda yazmaz. `cursor` alanı oturumda sayısal tarama konumu bulunup bulunmadığını gösterir.

## Chrome 156.0.8078.4 ile ilk kontrol

Her sekme sayısı için tek koşu yapıldı. Son örnekte iki profilin süreç ağacı RssAnon toplamı aşağıda MiB olarak veriliyor.

| Sekme | Saniye | Boşaltılan | Yüklü kalan | Kural kapalı | Kural açık |
|---|---:|---:|---:|---:|---:|
| 12 | 125 | 5 | 7 | 735.3 | 734.2 |
| 24 | 135 | 8 | 16 | 1169.2 | 1175.3 |

İki deneyde de form kontrolü ve boşaltılan bir sekmenin yeniden açılması başarılıydı. İlk deney sabit form değeriyle, ikinci deney rastgele değerle yapıldı. İkinci deneyin 85. saniyesinde oturumdaki sayısal sıra kaydı doğrulandı. Bu kısa örneklerde belirgin bellek tasarrufu gözlenmedi. Başka deneyler aynı anda işlemci kullandığından CPU kazanımı değerlendirilmedi. Kısa testler uzantının davranışını denetler. Önceki sürüme göre hız veya bellek kazancını kanıtlamaz.

## Sekmeye dönüş ölçümü

`scripts/bench_tabs.py`, deneme sonunda uzantının boşalttığı bir sekmenin yerel adresini bulur. Aynı adresi özgün profilde bellekte duran sekmeler arasında seçer. İki profilde de aynı sayfaya dönüş böylece eşleştirilir. Formdaki rastgele değer etkinleştirmeden önce ve sonra denetlenir. Koruma kontrolünden geçmeyen form, etkinleşmeyen sekme veya boşaltılmış karşılaştırma sayfası geçerli bir ölçüm olarak kabul edilmez.

`activation_ms` etkinleştirme çağrısından görünür ve yüklemesi tamamlanmış belgenin betikle doğrulanmasına kadar geçen süredir. Chrome olayları çağrıdan hemen önce dinlenmeye başlar. Süre kontrol sayfasında `performance.now()` ile hesaplanır. Sonuç tarayıcı ve uzantı iletişim maliyetini içerir. Ekrana ilk çizimin zamanını ölçmez. Belge doğrulaması başarısız olursa ölçüm reddedilir. Boşaltılmış sekme yoksa süre kaydedilmez. Katı bir doğrulama için `--require-discard` kullanın.

```bash
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/tavu-latency.jsonl \
  --batch 12 --trials 2 --stages 1 --seconds 100 --interval 5 --first baseline --require-discard
```

`--first` ilk turun başlatma ve etkinleştirme sırasını belirler. İkinci turda önceki sıra tersine döner. JSONL içinde `started_first` kaydı bu sırayı gösterir. İki tekil örnek dağılım veya yüzdelik hesabı için yeterli değildir.

[Ham dönüş ölçümlerinde](../benchmarks/chrome-v2/latency.jsonl) Chrome 156.0.8078.4 ile her turda 12 sekmenin dördü boşaltıldı. Her iki profilde form denetimi ve aynı sayfaya dönüş başarılı oldu.

| Tur | İlk açılan profil | Bellekteki sekme | Boşaltılan sekme | Ek süre |
|---|---|---:|---:|---:|
| 1 | Kural kapalı | 65,3 ms | 91,6 ms | 26,3 ms |
| 2 | Kural açık | 44,4 ms | 66,3 ms | 21,9 ms |

Önceki [12 sekmeli](../benchmarks/chrome-v2/first.jsonl) ve [24 sekmeli](../benchmarks/chrome-v2/second.jsonl) kontroller form ve yeniden açılma durumunu kaydeder. Bu iki eski dosyada dönüş süresi ölçülmedi.

## Alarm başına sayfa denetimleri

`--protected-percent` toplam arka plan sayfalarının yüzde kaçında form bulunacağını belirler. 0 ile 100 arasında tamsayı kabul eder. Her aşamanın sonunda istenen sayı yukarı yuvarlanır. Formlar sıraya dağıtılır. Seçenek verilmezse önceki deneylerdeki gibi yalnızca ilk sayfada form oluşturulur. Geçici denetleyici bütün formların ilk değerlerini bellekte tutar. Sonraki aşamalarda değerlerin üstüne yazmaz. Her örneklemede tüm form sekmelerinin yüklü kaldığını, deney sonunda ise her formdaki değerin korunduğunu kontrol eder. Bir sekme yeniden etkinleştirilirse bu kontrol dönüşten sonra da yapılır.

Yalnız geçici uzantı kopyasında işçi betiğine sayaç eklenir. Sayılar denetleyici sayfasının belleğine gönderilir ve deneyin sonunda `alarms` dizisi olarak yazılır. Asıl uzantıya ek izin veya telemetri eklenmez. Kayıtlarda adres, sekme kimliği, sayfa içeriği veya form değeri bulunmaz.

- `attempts` içerik denetimi için başlatılmış betik çağrısı sayısıdır.
- `inspected` tek bir doğru veya yanlış yanıtla tamamlanan denetim sayısıdır. Form bulunduğu için boşaltılmayan sayfa da sayılır.
- `discarded` tarayıcının boşaltmayı doğruladığı sekme sayısıdır.

Sıfır sayfalı alarm turları da kaydedilir. `--require-inspection` deney boyunca en az bir başarılı denetim gerektirir. 12 çağrı ya da dört boşaltma sınırının aşılması testi başarısız kılar. Tümü korumalı yükte `--require-discard` kullanılmaz.

```bash
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/korumali-100.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --protected-percent 100 --require-inspection
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/korumali-50.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --protected-percent 50 \
  --first tavu --require-inspection --require-discard
```

Chrome 156.0.8078.4 ile her oran için 24 sekmeli tek bir 135 saniyelik deney yapıldı. İki deneyde de tüm form değerleri korundu.

| Formlu sayfalar | Alarm sırasıyla denetimler | Alarm sırasıyla boşaltmalar | Yüklü kalan |
|---|---|---|---:|
| [24/24](../benchmarks/chrome-v2/protected-100.jsonl) | 0, 0, 12, 12 | 0, 0, 0, 0 | 24 |
| [12/24](../benchmarks/chrome-v2/protected-50.jsonl) | 0, 0, 8, 8 | 0, 0, 4, 4 | 16 |

İkinci deneyde bellekteki sekmeye dönüş 41,1 ms, boşaltılmış sekmeye dönüş 78,1 ms sürdü. Son örnekte iki profilin RssAnon toplamları arasında yalnızca 3,6 MiB fark vardı. Bu iki deney kontrol ve boşaltma sınırlarını doğruladı. Kalıcı bellek veya işlemci tasarrufu konusunda yeterli örnek yok.

## 0.2.1 ile gerçek Chrome sorgusu

[`7d91063` deneyi](../benchmarks/chrome-v2/query.jsonl) Chrome for Testing 156.0.8078.4 ile iki geçici profilde çalıştı. Yukarıdaki yüzde 50 form komutunda süre 125 saniyeydi ve işlemciler `taskset -c 4,5,10,11` ile sınırlandı. Dört alarm sırasıyla 0, 0, 8 ve 8 sayfayı denetledi. Son iki alarm dörder sekme boşalttı. İki profilde de 12 formun tüm değerleri sekmeye dönüşten sonra korundu.

| Profil | Yüklü sekme | Son RssAnon toplamı | CPU süresi | Sekmeye dönüş |
|---|---:|---:|---:|---:|
| Kontrol | 24 | 1.166,7 MiB | 11,29 sn | 231,6 ms |
| Tavu | 16 | 1.174,4 MiB | 11,68 sn | 360,8 ms |

Bu tek koşuda Tavu 7,7 MiB daha fazla anonim bellek kullandı ve sekmeye dönüş 129,2 ms daha uzun sürdü. Ölçüm, sorgunun sekmeleri seçip boşaltabildiğini doğruladı. Kontrol profilinde sekme boşaltma kapalıydı. Yeni sorgunun eski sorguya göre maliyeti bu deneyden çıkarılamaz.

## Sekme boşaltma ve görüntüleme süreçleri

Chrome for Testing 156.0.8078.4 ile aynı yerel sitede 24 sekme ve 12 form içeren iki deney eşzamanlı yürütüldü. Yukarıdaki 135 saniyelik yüzde 50 form komutu iki kez çalıştırıldı. İkinci komuta `--process-per-site` eklendi. Bu seçenek yalnız deneydeki iki geçici profile uygulanır. Dört tarayıcı da 4, 5, 10 ve 11 numaralı mantıksal işlemcileri paylaştı.

`renderers` Chrome’un bildirdiği tüm görüntüleme süreçlerini, `measured_renderers` ise Linux’ta RssAnon değeri okunabilenleri sayar. `renderer_anon_kib` bu süreçlerin RssAnon toplamıdır. `initial_renderers_gone` ilk örnekte bulunup şimdiki listede bulunmayan süreçlerin sayısıdır. Süreç kimlikleri kayda yazılmaz. Bir sekmenin hangi sürece ait olduğu ölçülmez.

Aşağıdaki değerler 80. ve 135. saniyelerdeki örneklerdir.

| Deney | Profil | Görüntüleme süreci | Bu süreçlerin RssAnon toplamı (MiB) | Tüm süreçlerin RssAnon toplamı (MiB) |
|---|---|---:|---:|---:|
| [Varsayılan](../benchmarks/chrome-v2/renderer-default.jsonl) | Kontrol | 29 → 29 | 1026,8 → 998,2 | 1198,6 → 1178,4 |
| [Varsayılan](../benchmarks/chrome-v2/renderer-default.jsonl) | Tavu | 29 → 29 | 1028,1 → 1006,5 | 1199,8 → 1186,7 |
| [Site başına süreç](../benchmarks/chrome-v2/renderer-shared.jsonl) | Kontrol | 6 → 6 | 475,9 → 467,8 | 640,0 → 640,8 |
| [Site başına süreç](../benchmarks/chrome-v2/renderer-shared.jsonl) | Tavu | 6 → 6 | 474,4 → 475,4 | 639,2 → 649,1 |

İki deneyde de Tavu sekiz sekmeyi boşalttı ve 12 formun değerleri korundu. 80. saniyeden son örneğe kadar ilk örnekteki görüntüleme süreçlerinden başka kayıp görülmedi. Her iki ayarda da son örnekte Tavu’nun toplamı kontrolden yaklaşık 8 MiB yüksekti. Farkın büyük bölümü görüntüleme süreçlerinde ölçüldü.

Site başına süreç seçeneği daha ilk boşaltmadan önce iki profilde de bellek kullanımını düşürdü. Bu farkı Tavu’ya bağlayamayız. Süreç paylaşımını artırmak, boşaltma sonrasında gözlenen küçük farkı açıklamaya yetmedi. Hangi bellek alanlarının tutulduğu ve daha uzun beklemede serbest bırakılıp bırakılmadığı bilinmiyor. Tek siteli bu yükten farklı siteler için sonuç çıkarılamaz.

## Boşaltma olmadan çalışan denetim profili

Önceki deneylerin kontrol profilinde de aynı uzantı ve test denetleyicisi yüklüydü. Boş site listesi alarmı kapatıyordu. `--scan-control` üçüncü bir geçici profil ekler. Bu profil gerçek izin ve sayfa kontrollerini yapar. Son boşaltma çağrısının yerine `would_discard` sayacını artırır ve aynı dört aday sınırını uygular. Bu sayaç tarayıcının boşaltmayı kabul edeceğini garanti etmez. Her iki kontrol profilinde de boşaltılmış sekme bulunursa test başarısız olur.

[Üç profilin ham verileri](../benchmarks/chrome-v2/scan-control.jsonl) Chrome for Testing 156.0.8078.4 ile kaydedildi. Dört mantıksal işlemciyi paylaşan üç profilde de aynı 24 yerel sekme ve 12 form vardı.

```bash
taskset -c 4,5,10,11 python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" \
  --out /tmp/scan-control.jsonl --batch 24 --trials 1 --stages 1 --seconds 135 \
  --interval 5 --protected-percent 50 --first tavu --require-inspection --require-discard --scan-control
```

Her bellek sütunu, belirtilen zaman aralığındaki üç RssAnon toplamının ortancasıdır.

| Profil | 65–75 sn (MiB) | 125–135 sn (MiB) | Denetim | Boşaltma | Dönüş (ms) |
|---|---:|---:|---:|---:|---:|
| Site listesi boş | 1192,2 | 1170,1 | 0 | 0 | 271,1 |
| Yalnız denetim | 1189,8 | 1182,9 | 16 | 0 | 362,4 |
| Denetim ve boşaltma | 1189,7 | 1176,3 | 16 | 8 | 3305,7 |

İki etkin profil de 16 sayfayı denetledi. Yalnız denetim profili sekiz olası boşaltma kaydetti. Tavu sekiz sekmeyi gerçekten boşalttı. Üç profilde de 12 formun değerleri korundu. Son zaman aralığında Tavu yalnız denetimden 6,6 MiB daha az, boş site listesinden 6,2 MiB daha fazla anonim bellek kullandı. Taranan sayfalarda çalıştırılan kodun ve arka plan işçisinin maliyetleri bu ölçümde birlikte görülür.

Üç profilde de uzantı yüklü olduğundan kurulumun tek başına bellek maliyeti ölçülmedi. Boşaltma sonrası aynı adayların sonraki alarmlarda tekrar seçileceği garanti edilemez. Sistem yükü yüksekti ve sekmeye dönüş her profilde bir kez, sırayla ölçüldü. Tavu’daki 3,3 saniyelik dönüşü ve bellek farklarını başka iş yüklerine genellemek için yeterli tekrar yok.

## Aynı alarmdaki izin sorguları

İşçi, başarılı bir `chrome.permissions.contains` çağrısının yanıtını yalnızca o alarm boyunca aynı protokol, sunucu ve port için tekrar kullanır. Ret yanıtları da o turda geçerlidir. Sorgu hata verirse ilgili sekme atlanır ve sonraki sekmede izin yeniden sorulur. Bir izin kaldırılırsa veya yerel ayar değişirse işçi devam eden taramayı keser. Yanıtlar diske yazılmaz.

Her belge kendi köken, görünürlük, form ve ARIA kontrollerinden geçer. Boşaltma öncesi sekme durumu ve tercihler yeniden okunur. Aynı kökenden 24 yapay sekmenin yarısının korunduğu testte ilk sekiz sayfa incelendi ve dört sekme boşaltıldı. `dd7cb89` sürümünde sekiz izin sorgusu yapılırken güncel işçi bir sorgu yaptı. Sonraki alarmda izin yeniden soruldu. Bu karşılaştırma yalnızca API çağrılarını sayar. Üç profilli gerçek Chrome deneyi bu değişiklikten önce yapıldı.

## Sonraki çalışma

Üç aşamalı 12, 24 ve 36 sekme testini, tarayıcı başlatma sırası dönüşümlü olacak şekilde tekrarla. 0.1.0 ve 0.2.0 karşılaştırmasında korumalı sayfaların oranını değiştirerek alarm başına denetim sayısı, işlemci zamanı, bellekte kalan sayfa sayısı ve sekmeye dönüş gecikmesini birlikte ölç. Özel kullanıcı profillerini bu deneye dahil etme.
