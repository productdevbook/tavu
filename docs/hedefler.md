# Çalışma ayarını hedefe göre seçme

`./tavu optimize --goal speed --confirm-runs 5 -o sonuc -- node app.js` komutu daha kısa sürede biten bir ayar arar. `./tavu verify sonuc` programı çalıştırmadan kararı denetler. Hedef verilmezse Tavu süre ve bellek kazancını birlikte arar.

Her sınır her ölçüm girdisinde ayrı uygulanır. Medyanlar aynı girdinin özgün komutuyla karşılaştırılır.

| Hedef | Süre | Bellek | CPU süresi | Eşleşmelerin en az üçte ikisinde düşmesi gereken |
|---|---|---|---|---|
| `both` | En az %3 düşüş | En az %3 düşüş | Artamaz | Aynı koşuda süre ve bellek |
| `speed` | En az %3 düşüş | En çok %5 artış | Artamaz | Süre |
| `memory` | En çok %5 artış | En az %3 düşüş | En çok %5 artış | Bellek |

Tavu geçen adayları hedeflenen değerin özgün değere oranına göre sıralar. `both` için süre ve bellek oranlarını çarpar. Girdiler üzerindeki geometrik ortalaması en düşük adayı seçer. Eşitlikte ilk aday önde kalır. Chromium aynı kuralları anonim RSS toplamıyla uygular.

`--confirm-runs` ile yeni ölçümler de aynı koşulları sağlamalıdır. `--sustain-seconds` ile süre ve CPU süresi başarılı istek başına hesaplanır. Bellek sunucu ağacının örneklenen tepe PSS değeridir. `--sustain-latency` her hedefte ek bir koşul getirir. p95 ve p99 medyanları artamaz. Her biri eşleşmelerin en az üçte ikisinde özgün değeri aşmamalıdır.

`report.json` ve `manifest.json` hedefi kaydeder. Eski paketlerde ikisinde de hedef yoksa `verify` kararı `both` ile yeniden hesaplar. Dosya özetleri ve hedef karşılaştırması kazara değişiklikleri saptar. Paket imzalı değildir.

## Ek ayarlar

`speed` ve `memory` için ortam başına bir bağımsız aday eklendi. Komutta, girdi argümanlarında veya ortamda aynı ayar verilmişse Tavu o adayı atlar.

| Ortam | Ek aday | Neden deneniyor? |
|---|---|---|
| OpenJDK 21 | `-XX:TieredStopAtLevel=1` | Kısa işte derleme maliyetini sınırlarken çöp toplayıcı seçimini JVM’ye bırakır. |
| Node.js 24 | `--single-threaded-gc` | V8’in arka plandaki çöp toplama işlerini kapatır. CPU süresi azalabilir, duraklamalar uzayabilir. |
| Bun 1.5 | `BUN_JSC_useConcurrentGC=false` | JavaScriptCore eşzamanlı çöp toplamayı kapatır. Bu iç ayar sürüme bağlıdır. |
| Go 1.27 | `GOGC=150` | Varsayılan 100 yerine daha yüksek büyüme hedefi daha seyrek çöp toplamaya ve daha fazla bellek kullanımına yol açabilir. |

Ayarları kurulu sürümlerde şu komutlarla kontrol ettik.

```bash
java -XX:+PrintFlagsFinal -version
node --v8-options
bun --help
BUN_JSC_useConcurrentGC=false BUN_JSC_dumpOptions=2 bun -e 'console.log(1)'
go doc runtime
```

Bun yardımında düşük bellek modu `--smol` yer alır. Ek ayarı JavaScriptCore seçenek dökümünde varsayılanı açık, denemede kapalı olarak gördük. Java için `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS` ve `_JAVA_OPTIONS`, Node.js için `NODE_OPTIONS` da denetlenir. Go’da `GOMEMLIMIT` veya `GOGC` tanımlıysa çöp toplama adayları atlanır.

Tek hedefte kodla birleştirilecek ortam ayarını ön denemedeki en kötü hedef oranına göre seçeriz. Her girdide en az %3 kazanç gerekir. Aynı ölçütle en fazla iki Go paralellik sınırı hız için `GOGC=150`, bellek için `GOGC=50` ile denenir. Varsayılan hedefte [önceki kural](go.md) geçerlidir. Ön deneme seçim hesabına girmez.

## Gerçek araçlarla işlev kontrolü

[Deney betiği](../scripts/bench_goals.py) her araçta sırayla `both`, `speed` ve `memory` hedeflerini dener. Her hedef için özgün komutu yeniden ölçer. Kaynak dönüşümü ve BOLT kapalıdır. Ölçümler geçen süre, CPU süresi ve tepe RSS değeridir. Standart çıktının ve hata akışının SHA-256 özetleri özgün komutla eşleşmelidir. Son sütundaki girdi yalnızca çıktı kontrolüne girer.

| Araç | İlk girdi | İkinci girdi | Ayrı doğrulama |
|---|---|---|---|
| OpenJDK 21.0.13.1 javap -c | HashMap, ArrayList, TreeMap, Arrays | String, Math, BigInteger, BigDecimal | java.io.Closeable |
| Node.js 24.22.1 ile Acorn 8.18.0 | dist/acorn.mjs | dist/acorn.js | dist/bin.js |
| Go 1.27.1 gofmt | net/http | encoding/json | go/types |

Acorn paketinin dizinini ikinci argümanda verin. Derlemeden sonra ilk deneme küçük girdilerle hazırlık kontrolüdür. İkinci deneme tablodaki girdilerle üç tekrar yapar. İlk seçimi geçen en iyi aday varsa üç yeni tekrarla sınar.

```bash
python3 scripts/native.py
python3 scripts/bench_goals.py prova node_modules/acorn --small --runs 3
python3 scripts/bench_goals.py kontrol node_modules/acorn --runs 3
```

### Namespace sonuçları

Namespace 8x16 makinesinde `ubuntu:24.04` kapsayıcısında aynı araç sürümleriyle dokuz deney yapıldı. İlk aşama ve ikinci ölçüm yedişer tekrardır. Makinede başka iş çalışmadı. Komut `python3 scripts/bench_goals.py sonuc node_modules/acorn --runs 7` idi. [Dokuz ham raporun](../benchmarks/runtime-namespace/) geldiği paketler `tavu verify` denetiminden geçti.

| Araç | both | speed | memory |
|---|---|---|---|
| javap | client | client | client |
| Acorn | Özgün | Özgün | Özgün |
| gofmt | Özgün | Özgün | Özgün |

javap için `client` ikinci ölçümde de her hedefte kazandı. Değerler ikinci ölçümün medyanlarıdır ve özgün → aday sırasındadır.

| Hedef | Girdi | Süre (ms) | CPU (ms) | Tepe RSS (MiB) |
|---|---|---:|---:|---:|
| both | İlk | 232 → 164 | 701 → 307 | 164,4 → 71,2 |
| both | İkinci | 256 → 173 | 783 → 314 | 171,8 → 74,1 |
| speed | İlk | 224 → 154 | 668 → 290 | 164,2 → 70,9 |
| speed | İkinci | 243 → 160 | 746 → 294 | 171,3 → 74,5 |
| memory | İlk | 257 → 173 | 766 → 320 | 164,6 → 71,2 |
| memory | İkinci | 252 → 173 | 788 → 313 | 171,7 → 74,2 |

- Yeni `tier-one` adayı javap için `speed` ve `memory` hedeflerinin ilk aşamasını geçti. `client` daha iyi sıralandığı için seçilmedi.
- gofmt `speed` ölçümünde yeni `GOGC=150` adayı süreyi %6,6 ve %4,7 düşürdü, yedi eşleşmenin yedisini de kazandı. İkinci girdide bellek %10,6 arttığı için %5 sınırını aştı ve elendi.
- gofmt `memory` ölçümünde `GOMAXPROCS=1` belleği %45,8 ve %26,7 düşürdü, süreyi 3,3 ve 2,0 katına çıkardı.
- Acorn’da hiçbir ayar her iki girdide de %3 kazanç sağlamadı.

Yeni hedefler bu üç araçta `both` ile seçilenden farklı bir sonuç vermedi.

### Yerel kararlar

Bu ilk kontrol paylaşılan ve yoğun bir makinede yapıldı. Performans sonucu için yukarıdaki Namespace ölçümünü kullanın. Aşağıdaki hücreler iki girdili yerel koşularda başlatıcıya hangi ayarın yazıldığını gösterir. [Ham raporlar](../benchmarks/runtime-local/) her hedefin kendi özgün komutunu, adaylarını ve varsa ikinci ölçümünü içerir. Dokuz paketin tümü `tavu verify` denetiminden geçti.

| Araç | both | speed | memory |
|---|---|---|---|
| javap | client | client | client |
| Acorn | Özgün | Özgün | Özgün |
| gofmt | Özgün | Özgün | Özgün |

- javap için üç ikinci ölçümde de `client` seçildi. Bu aday `-XX:TieredStopAtLevel=1` ile `-XX:+UseSerialGC` seçeneklerini birlikte kullanır. Yeni eklenen tek başına derleme sınırı seçilmedi.
- [Acorn bellek kontrolünde](../benchmarks/runtime-local/acorn-memory.json) `v8-small` iki girdide de RSS değerini %3’ten fazla düşürdü. İlk girdide süre %9,4, ikinci girdide CPU süresi %7,4 arttığı için elendi.
- [gofmt hız kontrolünde](../benchmarks/runtime-local/gofmt-speed.json) `GOMAXPROCS=4` ile iki süre medyanı da düştü. Her girdide üç eşleşmeden yalnızca biri daha hızlıydı. [Bellek kontrolünde](../benchmarks/runtime-local/gofmt-memory.json) `GOMAXPROCS=1` ile RSS %44,0 ve %33,8 düştü, süre %46,2 ve %27,0 arttı.

Yeni eklenen bağımsız ayarların hiçbiri bu kontrollerde seçilmedi. Kararları ayrı makineler veya farklı hedef koşuları arasında hız karşılaştırması için kullanmayın.
