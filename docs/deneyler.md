# Tavu deneyleri

Bu ölçümler Ubuntu 24.04 x86-64, AMD Ryzen 5 3600, Python 3.12.3, Node.js 24.22.1 ve OpenJDK 21 ile alındı. Tarayıcı sürümleri ilgili raporlarda bulunur. Makine başka işlerde de kullanılıyordu. Bazı deneylerin çalışma süreleri kesişti. Her grubun özgün sürümü aynı deney içinde ölçüldü. Ayrı deneyler arasında küçük farklara anlam yüklemeyin.

[Çevrimdışı raporu açın](sonuclar.html). Rapor seçeneğin neden kabul veya reddedildiğini gösterir. Her örnek yalnız çalıştırıldığı girdiler için kanıt sağlar. Test grupları program nüfusunu temsil etmez. Kaynak arşivindeki ham JSON dosyalarından raporu yeniden oluşturmak için depo kökünde `python3 scripts/summary.py` çalıştırın. Bu komut yalnızca türetilmiş HTML ve sekme özeti dosyalarını yeniler. Ölçümleri baştan almak için aşağıdaki örneklerde yeni çıktı dizinleri kullanın.

## Tarayıcı

```bash
./scripts/bench_chromium.sh /yol/chrome seri
./tavu optimize -o kurulu --runs 9 --tabs 24 --sites 3 --settle 14 -- google-chrome
./tavu optimize -o yuz --runs 5 --tabs 100 --sites 4 --settle 5 -- google-chrome
```

Her denemede yeni profil ve başsız tarayıcı başlatılır. Deney 8 MiB dizi ve 300 paragraf oluşturan yerel sayfalar kullanır. Farklı .test alan adları yerel sunucuya yönlendirilir. Her sayfanın ürettiği sekme başlığı doğrulanır. Deney gerçek internet gecikmesini, video oynatımını, kaydırma akıcılığını veya sekme değiştirme süresini ölçmez.

Chrome for Testing 156 ile 24 sekme ve 3 site, 24 sekme ve 24 site, 48 sekme ve 4 site senaryolarında her seçenek dokuz kez ölçüldü. Bellek başlık kontrolünden 18 saniye sonra okundu. İlk ve son grupta altı oluşturucu süreç hedefi seçildi. 24 ayrı siteyle on süreç hedefi dokuz koşunun beşinde iki ölçüyü birlikte düşürdü. Tavu altı başarı aradığı için özgün ayar kaldı. Süreç sayısı sınırı tarayıcının site izolasyonu kararlarını geçersiz kılmaz. Testin özel otomasyon bayrakları masaüstü başlatıcısına taşınmaz.

Kurulu Chrome 149'da 24 sekme ve 3 siteyle altı süreç hedefi dokuz eşleştirmenin dördünde süre ve belleği birlikte düşürdü. Tavu özgün sürümü seçti. 100 sekme ve 4 siteyle aynı hedef beş koşunun tamamında kazandı. Bu ikinci grupta medyan yükleme süresi 2,247 saniyeden 1,629 saniyeye, CPU süresi 9,48 saniyeden 5,45 saniyeye ve anonim RSS toplamı 3.380 MiB'den 1.326 MiB'ye indi. İki sonuç farklı iş yükleri için geçerlidir. Bekleme süreleri sırasıyla 14 ve 5 saniyedir.

Tarayıcı deneyinde /proc üzerinden her sürecin RssAnon alanı toplanır. Ölçü tepe değer veya tüm sistemin fiziksel bellek farkı olarak yorumlanmamalı. Tarayıcı korumaları nedeniyle tüm süreçlerin PSS değerleri okunamadı. CPU ölçüsü o anda erişilebilen süreçlerin işlemci zamanından türetilir. Başlangıç, sayfa yükleme ve bekleme süresini kapsar. Gruplar arasında bekleme süreleri farklıdır.

### Uzantı deneyi

```bash
python3 scripts/bench_tabs.py --chrome /yol/chrome --out sekmeler.jsonl
```

Uzantı yüklemeyi destekleyen Chrome for Testing kullanıldı. İki tarayıcı yan yana çalıştı. Birinde kural kapalı, diğerinde açıktı. Sıra ikinci deneyde değiştirildi. Uzantının test kopyası yalnız yerel sunucu için hazır izin içeriyordu. Her iki deney 12, 24 ve 36 arka plan sekmesiyle üçer 400 saniyelik aşamadan oluştu. Her sayfa 12 MiB diziye erişir. Test uzantısında altı sekme hedefi ve bir dakika bekleme ayarlandı.

`benchmarks/tabs.jsonl` her 20 saniyedeki örneği kaydeder. Özet her aşamanın son altı örneğinin medyanıdır. İki deneyde de 36 sekmenin 30'u boşaltıldı. Form içeren sayfa korundu ve bir sekme yeniden yüklendi. Altı aşamanın her birinde RssAnon farkı %1 altında kaldı. Uzantının bu ölçümde anlamlı bellek kazancı gösterdiği söylenemez. Bu sonuç süreç hedefi deneyinden bağımsızdır.

## Kurulu araçlar

```bash
./tavu optimize -o javap --runs 9 --cases example/javap-cases.json --verify-cases example/javap-verify.json -- java -m jdk.jdeps/com.sun.tools.javap.Main -c
./tavu optimize -o toplu --runs 9 --cases example/javap-batch.json --verify-cases example/javap-verify.json -- java -m jdk.jdeps/com.sun.tools.javap.Main -c
python3 scripts/bench_linux.py linux-deney --joint --runs 9 --lines 1200000 --cpu 8
```

Java sınıflarını inceleyen javap için kısa JVM işlerine yönelik seçenekler her iki deneyde de seçildi. Aynı ayarlar uzun ömürlü sunucularda aynı sonucu vermeyebilir. Bellekteki çalıştırma kodu ve çöp toplama davranışı zamana göre değişebilir. javap testleri sınıf dosyalarına yazmaz.

Linux programları için `--cpu 8` makinede erişilebilir bir mantıksal işlemciyi seçer. Makinenizde yoksa kaldırın. Sabit tohumlu 1,2 milyon satırla gzip, sort, mawk, sed, zstd ve bzip2 için ikişer girdi denendi. Altı araçta da özgün sürüm seçildi. Seçimden sonra farklı ve daha küçük veriyle çıktı kontrolü geçti. Ham sonuçlar `benchmarks/real/joint/` altında. `real/start/` önceki tek hedefli deneye aittir.

## Derlenmiş örnekler

```bash
gcc -O3 -fopenmp -Wl,--emit-relocs example/histogram.c -o histogram
taskset -c 0-5 ./tavu optimize -o renk --runs 11 --cases example/histogram-cases.json --verify-cases example/histogram-verify.json -- ./histogram
javac -d siniflar example/Rows.java
jar --create --file rows.jar --main-class Rows -C siniflar .
./tavu optimize -o java-deney --runs 9 --cases example/jar-cases.json -- rows.jar
python3 scripts/check_arm64.py --count 128
```

OpenMP örneğinde her iş parçacığı kendi renk dağılımını tutar. Altı mantıksal işlemciye izin verilen testte üç iş parçacığı seçildi. Bu, çalışma ayarındaki bir değişikliktir. Tavu derlenmiş uygulamaya kaynak kodunu okumadan uygular. ARM64 örneğinde LLVM BOLT dönüşümü sonrası QEMU altında 128 girdi eşleşti. Dosya boyutu 9.144 bayttan 333.808 bayta çıktı. ARM donanımında hız ölçülmedi.

WebAssembly boyut deneyinde modül 556 bayttan 316 bayta indi. Ayrı çalışma deneyinde bellek ölçütü sağlanmadığından özgün sürüm korundu. `benchmarks/counter.json` ile `benchmarks/heap.json` sırasıyla CPU ve tepe bellek hedefli ayrı deneylerdir. İkisini birlikte iyileştirme ölçütü bu sonuçlara uygulanmadı.

## Kaynak taraması ve Node.js

```bash
./tavu analyze node python3 java gzip sort mawk sed zstd bzip2 example/rows.cjs example/rows.py --report tarama.json
./tavu profile --report profil.json -- example/rows.cjs 16000
./tavu optimize -o kayitlar --cases example/rows-cases.json --verify-cases example/verify.json -- example/rows.cjs
./tavu optimize -o servis --probe example/probe.py --warmup-ms 150 --tree-ms 20 -- node example/server.cjs
```

Tam taramada iki Chrome sürümü dahil 14 ELF dosyasındaki yaklaşık 138 milyon komut incelendi. Kısa geri dallanma bölgelerinde 11 dosyada kopyalama, 11 dosyada bellek ayırma çağrıları görüldü. Sembolleri kayıp ve satır içine alınmış işlemler gözden kaçabilir. Gereksizliği yalnızca komut dizisine bakarak belirlemek mümkün değildir.

Kasıtlı olarak her adımda dizi kopyalayan Node.js örneğinde CPU örneklerinin yaklaşık %71'i collect içinde, %20'si çöp toplamada görüldü. Dönüşüm her turda kopyalamayı kaldırdı. `benchmarks/node-verified.json` son ölçümdür. İki ölçüm girdisinden ayrı dört küçük doğrulama girdisi kullanıldı. Sunucu örneğinde istemci üç yanıtı bağımsız hesaplanan değerlerle karşılaştırdı.

Node.js çalıştırıcısının tamamını BOLT ile yeniden yazan ilk deneyde program çöktü. Bu dosya dağıtıma alınmadı. Sonraki geçiş Node.js sembolleri tespit edildiğinde dönüşümü seçili yerel Node işlevlerine sınırlar. Sınırlı kopya üç iş yükünde 11 tekrarı geçti ancak ortak kazanç koşulunu sağlayamadı. `benchmarks/node-scoped.json` özgün çalıştırıcıyı seçti. JS örneğinin kazancı betiğin değişmesinden gelir. Python dizi ve toplama örneklerinde de iki hedef birlikte sağlanmadı.

## Paket doğrulaması

100 sekme ve dört site deneyi tek dosyalı Tavu ile beşer kez tekrarlandı. Aynı altı süreç hedefi seçildi. Medyan yükleme 4,26 saniyeden 2,90 saniyeye, CPU süresi 10,45 saniyeden 5,94 saniyeye düştü. Anonim RSS toplamı yaklaşık %61 azaldı. İlk seriyle mutlak süreler farklı olduğundan her grubu kendi özgün sürümüyle karşılaştırın.

## Derlenmiş dosyada iki değişikliği birleştirme

Aşağıdaki örnek iki ayrı C dosyasını tek bir Linux ELF programına derler. Tavu yalnızca derlenmiş programı alır. Deneyde işlemci 9 kullanıldı. Kendi makinenizde erişilebilir bir işlemci seçebilir veya `taskset -c 9` bölümünü kaldırabilirsiniz.

```bash
gcc -O2 -Wl,--emit-relocs -DEXTERNAL_PIXEL example/heap.c example/pixel.c -o pixels
taskset -c 9 ./tavu optimize -o aday --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 9 -- ./pixels
./aday/run 320
```

İlk deneyde altı ayrı sürümden hiçbiri iki hedefi birlikte geçmedi. Sonraki deneyde on sürüm arasından `inline32+trim` seçildi. Bu aday, BOLT'un küçük işlevleri çağrı yerine yerleştirme eşiğini 32 bayta getirir ve glibc bellek ayarlarını başlatıcıda uygular. 192 parçalık girdide süre 239,2 ms'den 199,2 ms'ye, tepe RSS 74,0 MiB'den 38,7 MiB'ye indi. 320 parçalık girdide süre 409,2 ms'den 343,8 ms'ye, tepe RSS 122,5 MiB'den 63,7 MiB'ye indi. 2, 17 ve 100 parçalık girdiler ayrıca doğrulandı. Bu sentetik örnekte iki deneydeki aday listesi farklıdır. Doğrudan karşılaştırma için ikinci deneyin kendi özgün sürümünü kullanın.

GNU sort için ayrı deneyde 1,2 milyon satır ve iki sıralama biçimi kullanıldı. Önceki Linux taramasından farklı olarak işlemci ve iş parçacığı sayısı sabitlenmedi. Tavu çalıştırılabilir dosyada OMP_NUM_THREADS metnini gördüğü için farklı iş parçacığı sınırlarını denedi. Ters sıralamada dört iş parçacığıyla medyan tepe RSS 159,1 MiB'den 122,6 MiB'ye düştü, süre 399,5 ms'den 413,0 ms'ye uzadı. Bu deneyde birleşik adaylar denenmedi. Özgün sürüm korundu.

## Tavu 0.5 ile çok girdili ELF deneyi

Aynı piksel programında 192 ve 320 parçalık iki çalıştırmanın BOLT sayaçlarını ayrı ayrı topladık. Birleşik profilde `pixel_difference` için 100.663.296 giriş görüldü. Bu değer (192 + 320) × 192 × 1024 ile eşleşiyor. 2, 17 ve 100 parçalık girdiler yalnızca davranış doğrulamasında kullanıldı.

Dokuz tekrarlı karşılaştırmada 12 sürümden `profile+trim` seçildi. Küçük girdide `inline32+trim` daha hızlıydı. Aşağıdaki değerler tek bir deneydeki medyanlardır.

| Parça | Sürüm | Süre (ms) | CPU süresi (ms) | Tepe RSS (MiB) |
|---:|---|---:|---:|---:|
| 192 | Özgün | 257 | 238 | 74,0 |
| 192 | inline32+trim | 200 | 191 | 38,7 |
| 192 | profile+trim | 213 | 191 | 38,7 |
| 320 | Özgün | 410 | 390 | 122,5 |
| 320 | inline32+trim | 344 | 321 | 63,7 |
| 320 | profile+trim | 319 | 311 | 63,7 |

Bellek ayarı her iki adayda aynıydı. Toplam kazanç makine kodu değişiklikleri ile bellek ayarının birlikte uygulanmasına aittir. Profilin tek başına aynı sonucu vereceği çıkarılamaz. Ham değerler [piksel profili raporunda](../benchmarks/pixels-profile.json) bulunur.

## Tavu 0.6 ile ayrı sembol dosyası

```bash
gcc -O2 -g -Wl,--emit-relocs -DEXTERNAL_PIXEL example/heap.c example/pixel.c -o original
objcopy --only-keep-debug original hidden.sym
strip -o pixels original
objcopy --add-gnu-debuglink=hidden.sym pixels
mkdir bare
cp pixels bare/pixels
./tavu inspect pixels
./tavu optimize -o recovered --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 7 -- ./pixels
./tavu optimize -o without --cases example/heap-cases.json --verify-cases example/pixel-verify.json --runs 7 -- ./bare/pixels
```

Her iki grupta aynı dosyanın kopyası kullanıldı. Ölçümler kısmen eşzamanlı olarak farklı mantıksal işlemcilerde çalıştı (sırasıyla 9 ve 4). Her grubun adaylarını kendi özgün sürümüyle karşılaştırın.

Sembol dosyası bulunmayan grupta BOLT 14 işlevden 6'sını değiştirdi. Tavu özgün sürümü seçti. Diğer grupta Tavu adı farklı olan hidden.sym dosyasını bulup Build ID ve CRC32 değerlerini doğruladı. Kod yer değiştirme tablosu geri yüklendi ve `profile+trim` seçildi. Tepe RSS ve süre birlikte azaldı.

| Girdi | Özgün süre | Seçilen süre | Özgün RSS | Seçilen RSS |
|---|---:|---:|---:|---:|
| 192 | 218,4 ms | 188,9 ms | 74,0 MiB | 38,7 MiB |
| 320 | 388,0 ms | 317,5 ms | 122,5 MiB | 63,7 MiB |

Bu sentetik testte ayrı dosya aynı derlemeden üretildi. Gerçek uygulamalarda uygun sembol dosyası her zaman bulunmayabilir. Sembol dosyası, derleme sırasında oluşturulmamış yer değiştirme bilgilerini sağlayamaz.

ARM64 testini `python3 scripts/check_arm64.py --stripped --count 128` ile tekrarlayabilirsiniz. QEMU altında 128 çıktı eşleşti. Dosya boyutu 5.288 bayttan 333.712 bayta çıktı. Bu deney hız ölçmez.

### Kurulu altı araçta işlev sayıları

`python3 scripts/bench_linux.py deney --joint --runs 5 --lines 150000 --cpu 8` ile iki girdi ve beş tekrarla ölçüldü. Her satır tek bir BOLT geçişinin bildirdiği sayıları gösterir. Birden çok adayda aynı işlevler yeniden sayılmadı.

| Program | Algılanan | Yeniden yazılan | Seçim |
|---|---:|---:|---|
| gzip | 146 | 68 | Özgün |
| sort | 237 | 113 | Özgün |
| mawk | 243 | 157 | Özgün |
| sed | 228 | 116 | Özgün |
| zstd | 715 | 596 | Özgün |
| bzip2 | 74 | 24 | Özgün |

Altı programın ek doğrulama girdilerinde çıktılar eşleşti. Değişen işlev sayısı tek başına performans kazancı göstermiyor.

## Tavu 1.0

### Tarama maliyeti

Önce Node.js, kurulu Chrome, sort, zstd, grep, mawk, sed ve bzip2 üzerinde iki tarayıcının sayaçlarını karşılaştırdık. 71.800.691 komut için sonuçlar eşleşti. Eşzamanlı çalışmanın etkisini azaltmak için aşağıdaki ikinci ölçümde iki sürümü dönüşümlü ve tek tek çalıştırdık.

```bash
python3 scripts/native.py
python3 scripts/bench_scanner.py tarama-sureleri.json /usr/bin/python3 /usr/bin/{sort,zstd,grep,mawk,sed,bzip2}
```

[Beş ölçümün medyanları](../benchmarks/scanner.json) Tavu'nun kendi tarama maliyetini ve objdump süresini kapsar. Taranan programlar çalıştırılmadı. Python ile süre 4,28 saniye, CPU süresi 4,26 saniye oldu. C++ tarayıcısında süre 2,20 saniye, CPU süresi 1,94 saniye oldu. İki ölçümde de tepe RSS 21,75 MiB çıktı. Sonuçta hem statik sayaçlar hem de adlandırılmış çağrı ve olası döngü sayıları eşleşti.

Linux paketinde ön plan işlerini C yardımcısı başlatır. İşlemci süresini ve tepe RSS değerini wait4 üzerinden toplar. Süre, alt sürecin oluşturulmasından beklemenin tamamlanmasına kadar geçen zamandır. CPU süresi C yardımcısının harcadığı süreyi içermez. Bu nedenle eski sürümlerdeki çok kısa koşularla doğrudan karşılaştırma yapılmamalıdır. Tarayıcı ve sunucu deneylerinin ölçüm yöntemi ayrıdır.

### Dosya yazan komut

```bash
./dist/tavu-linux optimize --output-file output.jar --cases example/archive-cases.json --verify-cases example/archive-verify.json --runs 9 -o arsiv -- java -m jdk.jartool/sun.tools.jar.Main --create --no-manifest --file '{output}'
./dist/tavu-linux verify arsiv
./arsiv/run deneme.jar -C example rows.py
unzip -p deneme.jar rows.py | cmp - example/rows.py
```

OpenJDK 21 ile arşiv içeriği her çalıştırmada bayt düzeyinde karşılaştırıldı. Örnek dosyaları arşivleyen grupta medyan süre 330,3 ms'den 232,9 ms'ye, tepe RSS 49,9 MiB'den 42,9 MiB'ye indi. Uzantı dosyalarını arşivleyen grupta süre 281,9 ms'den 215,7 ms'ye ve tepe RSS 48,7 MiB'den 42,7 MiB'ye indi. İki grupta da aynı JVM ayarları seçildi. [Arşiv ölçümleri](../benchmarks/archive.json) bu makineye ve ölçüm anındaki girdilere aittir. Arşiv meta verileri farklı makinelerde değişebilir.

### V1 paketinde 100 sekme

`./dist/tavu-linux optimize -o tarayici-v1 --tabs 100 --sites 4 --settle 5 --runs 5 -- google-chrome` ile kurulu Chrome 149'da her seçenek beşer kez ölçüldü. [V1 tarayıcı ölçümlerinde](../benchmarks/chromium/v1.json) altı oluşturucu süreç hedefi bütün eşleştirmelerde hem bekleme öncesi süreyi hem anonim RSS toplamını düşürdü. Medyan açılış ve yükleme süresi 2,603 saniyeden 1,976 saniyeye, CPU süresi 9,85 saniyeden 5,65 saniyeye ve anonim RSS toplamı yaklaşık 3.386 MiB'den 1.327 MiB'ye indi. Bu başsız test dört yerel siteye aittir. Paylaşılan sayfalar birden fazla sayılabildiği için anonim RSS toplamı fiziksel bellek tüketimi olarak yorumlanmamalıdır.
