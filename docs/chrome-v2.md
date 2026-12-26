# Tavu Sekmeler 0.2.0

## Sekme seçimi

Onaylanan sitelerde yüklü ve tamamlanmış arka plan sekmelerinin en son kullanılan altısı varsayılan olarak ayrılır. Aynı erişim zamanına sahip sekmelerin sırası kimlik ile belirlenir. Yüksek kimlik öncelikli korunur. Kullanıcı bu sayıyı ayarlayabilir. Daha eski bir sayfadaki form, sabitlenmiş sekme veya ses oynatma durumu bu ayrılmış gruptan sayfa boşaltılmasına yol açmaz.

Her alarmda en fazla 12 aday incelenir ve en fazla dört sekme bellekten çıkarılır. Sınır, pahalı sayfa denetimlerine uygulanır. Sekme listesini alma ve sıralama maliyeti sekme sayısıyla büyür. Önceki sürüm dört başarılı boşaltma gerçekleşene kadar bütün adayları inceleyebiliyordu. Örneğin 1.000 form sayfasını denetlemek tek alarmda 1.000 betik çalıştırmayı gerektirebiliyordu.

Sıranın devamı `chrome.storage.session` içinde son incelenen sekmenin sayısal kimliği ve erişim zamanı ile tutulur. Sayfa içeriği veya adresi bu kayda girmez. Aynı sırada kalan 1.000 adayın tamamı, boşaltma yapılamadığında 84 alarmda taranır. Bu sınır çok sayıda korunmuş sayfanın bulunduğu durumlarda uygun bir sekmenin boşaltılmasını geciktirebilir.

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

## Sonraki çalışma

Üç aşamalı 12, 24 ve 36 sekme testini, tarayıcı başlatma sırası dönüşümlü olacak şekilde tekrarla. 0.1.0 ve 0.2.0 karşılaştırmasında korumalı sayfaların oranını değiştirerek alarm başına denetim sayısı, işlemci zamanı, bellekte kalan sayfa sayısı ve sekmeye dönüş gecikmesini birlikte ölç. Özel kullanıcı profillerini bu deneye dahil etme.
