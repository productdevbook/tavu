# On açık kaynak projesinde profil ile hızlandırma

**10 projenin 6’sında süre kazancı doğrulandı.** En büyük düşüş Jinja’da %34,08 oldu. Hiçbir projede tepe RSS %3 azalmadı. Dört aday reddedildi. Kurulamayan, ölçülemeyen ya da nedeni bulunup yaması denenmeyen proje kalmadı.

## Sonuçlar

Ölçek sütunu özgün sürümün tekil sürelerini, ok işareti ayrı yapılan yedi çiftin 4× medyanlarını gösterir. Değişim özgün değere göredir. Eksi değer iyileşmedir. Son sayısal sütun yamanın daha hızlı olduğu çiftleri sayar.

| Proje | Hedef işlev | 1× / 2× / 4× / 8× (ms) | Önce → sonra (ms) | Süre | Tepe RSS | Çift | Karar |
|---|---|---:|---:|---:|---:|---:|---|
| [attrs](../findings/attrs/) | `asdict` | 85 / 140 / 247 / 466 | 253,9 → 212,0 | -%16,50 | -%0,68 | 6/7 | Doğrulandı |
| [fast-deep-equal](../findings/fast-deep-equal/) | `equal` | 83 / 135 / 265 / 478 | 291,4 → 276,9 | -%5,00 | -%0,06 | 5/7 | Doğrulandı |
| [fast-json-stringify](../findings/fast-json-stringify/) | `asString` | 91 / 136 / 222 / 368 | 304,2 → 289,9 | -%4,71 | -%0,41 | 4/7 | Reddedildi |
| [h11](../findings/h11/) | `_process_event` | 74 / 121 / 209 / 411 | 193,1 → 194,4 | +%0,67 | -%0,03 | 3/7 | Reddedildi |
| [itsdangerous](../findings/itsdangerous/) | `want_bytes` | 127 / 239 / 477 / 863 | 466,8 → 523,3 | +%12,12 | +%0,13 | 3/7 | Reddedildi |
| [jinja](../findings/jinja/) | `getattr` | 131 / 206 / 422 / 865 | 363,8 → 239,8 | -%34,08 | -%0,08 | 7/7 | Doğrulandı |
| [jmespath.py](../findings/jmespath.py/) | `visit` | 108 / 194 / 380 / 729 | 434,0 → 341,8 | -%21,23 | +%0,07 | 7/7 | Doğrulandı |
| [markupsafe](../findings/markupsafe/) | `format_field` | 95 / 143 / 294 / 550 | 270,2 → 264,2 | -%2,23 | -%1,03 | 5/7 | Reddedildi |
| [parso](../findings/parso/) | `_add_token` | 133 / 207 / 409 / 726 | 337,8 → 301,2 | -%10,81 | -%0,46 | 7/7 | Doğrulandı |
| [tinydb](../findings/tinydb/) | `<lambda>` | 60 / 74 / 139 / 254 | 130,5 → 121,2 | -%7,17 | -%0,32 | 6/7 | Doğrulandı |

## Nasıl ölçtük?

[Ön kayıtta](ekosistem-plan.md) projeleri, sürümleri, girdileri ve kabul kuralını belirledik. GitHub’da yüzlerce veya binlerce yıldızı olan, değişikliğe izin veren ve kendi testleri bulunan kitaplıkları seçtik. Her biri için tek bir kullanım biçimi tanımladık. Bu seçim rastgele yapılmadı. Sonucu diğer projelere veya farklı veri dağılımlarına genelleyemeyiz.

Tek bir Namespace 8×16 makinesinde her projeyi ayrı bir kapsayıcıda kurduk. Python 3.12.16 için cProfile ile işlevin kendi süresini, Node.js 22.24.0 için V8 ile örnek sayılarını aldık. Fast JSON Stringify’da V8 bazı çağrıları çağıranın içinde gösterdiği için işlevi ayırmak üzere ek profilde satır içi genişletmeyi kapattık. Süre ölçümleri normal çalıştırıcıyla yapıldı. GitHub’da açık ve kapalı hata kayıtları ile değişiklik önerilerini başlıkta performans terimleri ve ayrıca ilgili işlev adıyla aradık. Arama sonuçları eksik olabilir.

Girdi sekiz katına çıktığında süreler yaklaşık 4,0–6,8 katına çıktı. Sabit başlangıç gideri ve tekil ölçüm gürültüsüyle birlikte bakıldığında doğrusalın üzerinde büyümeye ilişkin açık işaret yok. İlk ölçek taraması sırasında JMESPath testleri de çalışıyordu. Karar ölçümlerini tüm testler bittikten sonra sırayla yaptık. Aynı çağrıları sayarken attrs ve ItsDangerous için ayrı bir koşuda argümanları grupladık. Diğer sayılar profil, kaynak ve sabit girdiden çıkarıldı. Örneğin TinyDB’de her belge 25 farklı koşulla sınandı. 600 bin çağrı aynı sorgunun tekrarı değildi.

Her aday için önce ve sonra Python’da tüm pytest takımını, Node.js’te npm test komutunu çalıştırdık. Parso’nun aynı 14 testi iki sürümde de başarısız oldu. Kalan dokuz projede başarısız test yoktu. İki ayrı girdide ve zamanlanan her koşuda standart çıktı ve hata özetleri eşleşti. Bu kontrol tüm yan etkileri veya her girdiyi kapsamaz.

[Tavu ölçüm kodu](../tavu_core/measure.py) ve C yardımcısı ile süreç başlangıcı ve çıktı yazımı dahil geçen süreyi ve tepe RSS’yi aldık. Yedi çiftte ilk çalışan sürümü her tur değiştirdik. Deneyde süre **veya** bellek medyanı en az %3 düşmeli, kazanan ölçütte en az beş çift iyileşmeli, diğer ölçütte artış %5’i geçmemeliydi. Tavu’nun olağan seçim kuralı iki ölçütte de düşüş ister. Bu deney o kuralı değiştirmedi.

## Ortak nedenler ve elenen denemeler

- Jinja ve Parso olağan arama başarısızlıklarında istisna yakalıyordu. Sözlükte varsayılan değerle arama ikisinde de kazandırdı. Jinja’nın ilk denemesi anahtarı iki kez karşılaştırabildiği için tek aramaya geçtik.
- TinyDB, JMESPath ve fast-deep-equal sık tekrarlanan işlev çağrılarında gereksiz bir adım içeriyordu. Sırasıyla aktarıcı işlevi, genel argüman açılımını ve eşit değerlerde özyinelemeyi atlamak işe yaradı.
- Türe özgü kısa yolların sonucu değişkendi. attrs kazandı. MarkupSafe’te süre %2,23 düştü. ItsDangerous’ta ek tür denetimiyle süre %12,12 arttı. h11’in ilk adayı dört yeni mypy hatası verdi. Tür denetimini geçen sürüm %0,67 yavaşladı.
- Fast JSON Stringify’da kısa dizgileri yerleşik JSON işlevine vermek medyanda %4,71 kazandırdı ama yalnız dört çiftte daha hızlıydı.

## Teslim ve sınırlar

Tablodaki bağlantılar İngilizce teslim paketlerine gider. [Şema ve çalıştırma](../scripts/ecosystem/README.md) ile ham çiftler kararı bağımsız denetlemeyi sağlar. Altı pakette yama bulunur. TinyDB paketini temiz kapsayıcıda tekrar çalıştırdık. Yedi çiftin yedisinde de hızlandı. Bu ek koşuyu karara katmadık.

Kazançlar sabitlenen sürümler için geçerlidir. Örneğin [attrs değişikliği](https://github.com/python-attrs/attrs/pull/1463) benzer bir iyileştirmeyi zaten içeriyor. [JMESPath](https://github.com/jmespath/jmespath.py/pull/362) ve [fast-deep-equal](https://github.com/epoberezkin/fast-deep-equal/pull/158) için de örtüşen öneriler var. Altı sonuç altı yeni katkı anlamına gelmez.
