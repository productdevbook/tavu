# Tavu 2.0 geliştirme sürümü

Tavu bir program için daha hızlı ve daha az bellek kullanan bir çalıştırma biçimi arar. Linux üzerinde çalışır. Kodu başka bir dile taşımanız gerekmez. [Ölçüm raporunda](docs/sonuclar.html) başarılı ve başarısız denemelerin sonuçlarını inceleyebilirsiniz.

## V2 ile Node.js ve Bun

[Sürüm günlüğü ve sürekli yük kontrolü](docs/gelisim.md)

Aynı bağımsız JavaScript dosyasını iki ortamda ayrı ayrı ölçebilirsiniz. Tavu, Bun için `--smol` seçeneğini ve uygunsa dönüştürülmüş kodla birlikte kullanımını dener. Her ortamın özgün komutu kendi karşılaştırma temelidir. [Yerel API deneyi](docs/api-v2.md) ve [Namespace doğrulaması](docs/api-namespace.md) hız, bellek ve yanıt doğruluğu sonuçlarını gösterir.

```bash
./tavu profile -- bun example/rows.cjs 6000
./tavu optimize -o bun-sonuc -- bun run example/copy-sum.cjs 12000
./tavu optimize -o node-sonuc -- node example/copy-sum.cjs 12000
./tavu verify bun-sonuc
```

Kaynak dönüşümü için `.js`, `.mjs` veya `.cjs` dosyasını doğrudan `node`, `bun` veya `bun run` sonrasına yazın. Yalnız betik yolunu verirseniz varsayılan ortam Node.js olur. Bun kendi ayrıştırıcımızı Node.js kurulu olmadan da çalıştırabilir. Yerel modül bağımlılıklarına, TypeScript dosyalarına veya betik öncesinde başka bayraklara sahip komutlar bu dönüşümün kapsamı dışındadır.

Yeni `copy-sum` kuralı, bir döngüde her adımda kopyalanan ve ardından yalnızca sayısal toplam almak için kullanılan yerel diziyi kaldırır. [Örnek işlevde](example/copy-sum.cjs) aynı sırada doğrudan toplama yapar. `--no-source` kaynak değişikliklerini kapatır. `--no-combine` birleşik denemeleri kapatır.

[Kaynak dönüşümü ve bellek ayarı](docs/products-matrix.md) deneyinde dört komut aynı makinede karşılaştırılır. `./tavu latency-report benchmarks/products-matrix-bun.json` ile hangi koşulda belleğin azaldığını görebilirsiniz.

[İstenen kategorinin satırlarını üretme](docs/products-stride.md) deneyinde Tavu tüm tabloyu bellekte tutan eski yöntemle yeni yöntemi ayrı ayrı ölçer. İki kopyayı aynı çalıştırıcı ayarlarıyla karşılaştırmak için `./tavu latency-report benchmarks/products-stride-paired.json` kullanın.

[Sabit ürün tablosu deneyi](docs/products.md) Node.js ve Bun için üç yük düzeyinde istek sayısını, RAM tüketimini ve p99 gecikmesini karşılaştırır. Tavu ölçümlerde yeterli kazanç sağlayamayan dönüşümü uygulamaz. [Düşük bellek deneyi](docs/products-low.md) için `./tavu latency-report benchmarks/products-low-namespace.json` komutu istek başına CPU değişimini de gösterir.

[Toplu veri deneyinde](docs/json-kopya.md) Tavu, yerel kayıt dizilerinin JSON üzerinden kopyalandığı durumları saptar. Veri türleri uygunsa diziyi yeniden kullanır. Diğer durumlarda özgün JSON işlemini çalıştırır.

## Derlenmiş programın boyutunu küçültme

`./tavu compact ./program -o ./program-small` uygun Linux ELF dosyasından sembolleri ve hata ayıklama verilerini ayıklar. Özgün dosyayı korur. [Node.js, Bun, Chrome ve Go sonuçları](docs/compact.md) disk boyutunu ve çalışırken kullanılan belleği ayrı değerlendirir.

[Beş saatlik API deneyi](docs/uzun-deney.md) Node.js ve Bun sunucularını 30, 90 ve 180 saniyelik yüklerde karşılaştırır.

[Boşta bellek deneyi](docs/bosta-bellek.md) aynı sunucuda art arda yükler bittikten sonra kalan RAM’i ölçer. Ürün API’sinde dönüşüm ve düşük bellek ayarıyla beş saniye sonraki medyan PSS Node.js’te %3,0 azaldı, Bun’da %3,5 arttı. Arşivi okumak için `./tavu idle-report benchmarks/idle-node-low.json` kullanın.

## Seçimi yeni ölçümlerle doğrulama

`--confirm-runs 5` ile Tavu ilk aşamada seçtiği adayı özgün komutla beş kez daha karşılaştırır. İlk adayın kazancı doğrulanmazsa `--confirm-limit 2` ile ilk aşamayı geçen sıradaki aday da denenebilir. [İkinci ölçüm ve örnek sonuçlar](docs/dogrulama.md).

## Kodu nereden okumalı?

1. [Komut satırı](tavu.py) istenen işlemi seçer.
2. [Optimizasyon motoru](tavu_core/optimize.py) programı tanır, adayları üretir ve seçimi yapar. `combinations` birleşik sürümleri önerir. `joint_choice` ölçümler üzerinden karar verir.
3. [C yardımcısı](native/runner.c) hedef süreci başlatır. [C++ tarayıcısı](native/core.cpp) objdump çıktısını satır satır işler. [Ölçüm](tavu_core/measure.py) süre, CPU, RSS ve isteğe bağlı PSS verilerini toplar. [Tarayıcı deneyi](tavu_core/chromium.py) ayrı bir ölçüm yolu kullanır.
4. [ELF işleme](tavu_core/bolt.py), [Python](tavu_core/source.py) ve [JavaScript](tavu_core/js_rewrite.mjs) dönüşümleri farklı adayların nasıl üretildiğini gösterir.
5. [Birleşik aday testleri](tests/test_combinations.py) ile [deney notları](docs/deneyler.md) sonuçların nasıl doğrulandığını açıklar.
6. [V1 Node.js ve Bun API testi](docs/api.md) aynı HTTP yüküyle istek sayısını ve sunucu belleğini karşılaştırır.

## Linux dağıtımları

- `dist/tavu-linux` tek dosyalık x86-64 pakettir. Ubuntu 24.04 üzerinde sınandı. Python yorumlayıcısını, C ölçüm yardımcısını ve C++ tarayıcısını içerir. Sisteme ayrıca Python kurmanız gerekmez. Dinamik Linux sistem kitaplıkları ve çalıştırılabilir geçici dizin gerekir.
- `./tavu` kaynak dizinindeki komuttur. `dist/tavu` küçük Python paketidir. İkisi için Python 3.11+ gerekir. Yerel yardımcılar yoksa Python tarayıcısı ve GNU time kullanılır.
- Hedefin kendi çalışma ortamı ayrıca gereklidir. Örneğin Node.js betiği için Node.js, JAR için Java, ELF taraması için binutils ve makine kodu değişiklikleri için LLVM BOLT kullanılır. `doctor` hangi araçların bulunduğunu gösterir.

Tek dosyalık paketi indirdiyseniz aşağıdaki örneklerde `./tavu` yerine paketin yolunu yazın.

```bash
chmod +x ./dist/tavu-linux
./dist/tavu-linux doctor
./dist/tavu-linux optimize -o tarayici --tabs 24 --sites 3 -- google-chrome
./dist/tavu-linux verify tarayici
./tarayici/run
```

## İlk deneme

Kaynak arşivinde Ubuntu 24.04 için temel paketleri `sudo apt install python3 time binutils nodejs` ile kurabilirsiniz.

```bash
./tavu doctor
./tavu analyze example/rows.cjs example/rows.py /usr/bin/sort --report tarama.json
./tavu optimize -o sonuc --cases example/rows-cases.json --verify-cases example/verify.json -- example/rows.cjs
./sonuc/run 16000
```

`analyze` hedefi çalıştırmadan inceler. `optimize` programı ve adayları **tekrar tekrar çalıştırır**. Yalnız güvendiğiniz, tekrarlı çalışması güvenli işleri ölçün. Dosya yazma, ağ isteği ve diğer yan etkiler her seferinde tekrarlanır. Tavu bir izolasyon ortamı sağlamaz. Deney için geçici veri kullanın.

Çıktı dizini yeni olmalı. Tavu girdi dosyasını düzenlemez. Sonuçta şunları bulabilirsiniz.

- `run` seçilen komutu başlangıç dizininde çalıştırır. Özgün komutun sabit argümanlarını kaydeder. Ek argümanları sonuna ekler. `--cases` değerleri ve `--stdin` yalnız ölçümde kullanılır.
- `report.html` çevrimdışı karşılaştırmayı ve seçim gerekçesini gösterir. `report.json` ham verileri, medyanları ve elenen adayları içerir.
- Kaynak değişikliği kazanırsa `optimized.*` ile `change.diff`, makine kodu değişikliği kazanırsa yeni bir çalıştırılabilir dosya eklenir. `release` özgün programın korunduğunu belirtir.

Başlatıcı yerel yollara ve çalışma ortamına bağlıdır. Sabit argümanlara parola veya anahtar koymayın. Hata mesajları rapora girebilir. Testlerinizden geçirmeden üretime almayın.

## Kendi programınız

Aşağıdaki her satır bağımsız bir örnek. `--` sonrasına normalde kullandığınız komutu yazın.

```bash
./tavu optimize -o js -- node app.js
./tavu optimize -o py -- uygulama.py veri.csv
./tavu optimize -o jvm -- uygulama.jar veri.txt
./tavu optimize -o yerel -- ./program veri.txt
./tavu optimize -o sirala --stdin sayilar.txt -- sort -n
./tavu optimize -o tarayici --tabs 24 --sites 3 --runs 9 -- google-chrome
```

| Girdi | Tavu neleri dener? |
|---|---|
| Bağımsız JS ve Python betiği | Sözdizimi ağacında tekrarlı dizi veya liste kopyalama ve geçici diziden toplam alma. Uygun örneklerde aynı dilde ayrı bir kopya üretir. |
| Node.js, Bun, Python, Java | V8 seçenekleri, Bun düşük bellek modu, Python bellek ayırıcısı ve JVM derleme veya çöp toplama seçenekleri. |
| [Go ile derlenmiş Linux programı](docs/go.md) | Go bölümleri saptandığında paralellik ve çöp toplama ayarlarını ölçer. Uygulama kaynak kodu gerekmez. |
| Derlenmiş Linux ELF | glibc ayarları, OpenMP bağımlılığı veya OMP_NUM_THREADS işareti varsa daha küçük iş parçacığı grupları, LLVM BOLT varsa makine kodunun yeniden düzenlenmesi. |
| Chrome veya Chromium | Argümansız tarayıcı komutunda geçici profillerle yerel sekme testi ve iki farklı oluşturucu süreç hedefi. [Sekmeye dönüş ve site başına süreç deneyi](docs/chromium-switch.md). |
| Diğer komutlar | Standart akışları karşılaştırılabilen ön plan görevlerinde glibc ayarlarını ölçebilir. Her program bu ayarları kullanmaz. |

`--no-source` kaynak değişikliğini, `--no-bolt` makine kodu değişikliğini kapatır. BOLT veya betik dönüştürücüsü uygulanamıyorsa diğer seçenekler ölçülebilir. Yerel modül bağımlılıkları olan, 4 MiB'ı geçen veya uygun kalıbı bulunmayan betikler yeniden yazılmayabilir. Dinamik dil özellikleri ve değişen dosya yolları davranışı etkileyebilir. Windows PE ve macOS Mach-O dönüşümü yoktur.

### Dosya üreten programlar

Beklenen çıktı için yalnızca dosya adını verin. Komuttaki ayrı `{output}` argümanı her koşuda yeni bir geçici dizindeki dosya yoluna dönüşür. Tavu normal dosyayı bulamazsa koşuyu reddeder. Bir adayın ürettiği dosyanın içeriği, standart çıktı ve hata akışı özgün programla eşleşmelidir. Dosya özeti ölçüm süresinin dışında hesaplanır.

```bash
./tavu optimize -o siralama --output-file sonuc.txt -- sort -o '{output}' README.md
./tavu verify siralama
./siralama/run siralanmis.txt
```

Bu modda başlatıcının ilk argümanı yeni çıktı yoludur. Başlatıcı var olan bir dosyanın üzerine yazmayı reddeder. Diğer dosyalar, dış servisler ve programın tüm yan etkileri kontrol edilmez. Tarayıcı ve sunucu deneylerinde bu seçenek kullanılmaz.

### Sonucu tekrar kontrol etme

`./tavu verify sonuc` programı çalıştırmadan `manifest.json` içindeki dosya özetlerini, medyanları ve Tavu'nun seçim kararını kontrol eder. Bu denetim yerel dosyaların kazara değiştiğini bulmaya yarar. Dışarıdaki programı, verileri veya kitaplıkları denetlemez. Manifest dijital imza içermez. Ölçümleri yenilemek için yeni bir hedef dizinle tekrar `optimize` kullanın.

## Kod ve bellek ayarlarını birlikte deneme

Tavu her yeni kod kopyasını bir çalışma ayarıyla da sınayabilir. Ön denemede kod bellekten kazandırıyorsa hız, diğer durumlarda bellek açısından en iyi ayarı arar. Ayar ilgili ölçüde her girdide en az %3 kazandırmalı. Adayları yeniden ölçer ve ek doğrulama girdilerini seçim hesabına katmaz. Bu adımı `--no-combine` kapatır.

### Derlenmiş programda çalışma profili

Tavu 0.5, uygun ELF dosyalarında her ölçüm girdisiyle ayrı bir BOLT profili toplar. Eğitim için ek sayaçlar içeren geçici bir kopya çalışır. Tavu çıktıları kontrol edip profilleri `merge-fdata` ile birleştirir. `--verify-cases` girdileri bu aşamanın dışında kalır. Kod yerleşimi değişen aday diğerleriyle aynı koşullarda yeniden ölçülür. `--no-profile` bu ek çalıştırmaları kapatır.

```bash
gcc -O2 -Wl,--emit-relocs -DEXTERNAL_PIXEL example/heap.c example/pixel.c -o pixels
./tavu profile --report profil.json -- ./pixels 8
./tavu report profil.json -o profil.html
./tavu optimize -o piksel --cases example/heap-cases.json --verify-cases example/pixel-verify.json -- ./pixels
./piksel/run 320
```

Bu özellik LLVM BOLT, işlev sembolleri ve `.rela.text` gerektirir. Sunucu deneyinde ve Node.js çalıştırıcısında ELF profili çıkarılmaz. Uygun profil alınamazsa `optimize` diğer adayları denemeye devam eder. HTML raporunda en sık kaydedilen 12 işlev girişini görebilirsiniz. İşlev giriş sayısı işlemci zamanından farklı bir ölçüdür.

### Hazır Linux programları

`./tavu inspect ./program` komutu hedefi çalıştırmadan ELF bilgilerini gösterir. [Kaynak sürümündeki inceleme komutu](docs/derleme.md#macos-ve-windows-programlarını-inceleme) macOS Mach-O ve Windows PE32+ dosyalarının mimarisini de okuyabilir. Tavu 0.6, sembolleri silinmiş programların `.gnu_debuglink` kaydını okuyabilir. Ayrı dosya başka bir klasördeyse `./tavu optimize --symbols ./arsiv/program.sym -o sonuc -- ./program veri.txt` kullanın. Sembol dosyası olmadan BOLT tarafından değiştirilebilen işlev sayıları da raporlanır. [Ayrıntılı kullanım](docs/derleme.md).

## Karar nasıl verilir?

Her `--cases` girdisi komutun sonuna eklenecek JSON dizisidir. Örneğin `[["11000"],["16000"]]`. `--verify-cases` aynı biçimde yalnızca doğruluk kontrolüne ayrılan farklı girdileri alır. Olağan komutlarda her çalıştırma başarılı olmalı, standart çıktı ve hata akışlarının SHA-256 özetleri eşleşmelidir. Çıktısı boş bir girdi varsa Tavu özgün sürümü korur. Aynı çıktı tüm davranışların eşleştiğini kanıtlamaz.

Varsayılan 7 tekrar, alt sınır 3. Sıra her turda değişir. Bir aday her ölçüm girdisinde şu koşulları sağlamalıdır.

1. Medyan geçen süre ve medyan bellek ayrı ayrı en az %3 azalmalı.
2. Medyan CPU süresi artmamalı.
3. Eşleştirilmiş koşuların en az üçte ikisinde hem süre hem bellek düşmeli.

Birden fazla aday geçerse süre ve bellek oranlarının çarpımının girdiler üzerindeki geometrik ortalaması en düşük olan seçilir. Eşikler istatistiksel güvence sağlamaz. Kısa işlerde başlatma masrafı belirleyici olabilir. Farklı girdiler, sürümler, donanım ve arka plan yükü sonucu değiştirebilir.

Varsayılan bellek ölçüsü tepe RSS değeridir. C yardımcısı Linux wait4 ile hedefin CPU süresini ve RSS değerini alır. Yardımcı bulunmazsa GNU time kullanılır. Bu durumda CPU süresinde ölçüm aracının kendi maliyeti de yer alır. Alt süreçlerin eşzamanlı toplamı için `--tree-ms 20` ile Linux /proc üzerinden PSS örnekleyebilirsiniz. Kısa tepe noktaları kaçabilir. İzin kısıtları varsa ölçüm durabilir.

## Tarayıcı ve sunucular

Tarayıcı deneyinde Chrome otomasyon kanalı ile başsız çalışır. Yerel sayfalar için ayrı geçici profiller kullanılır. Testin süresi başlatmadan tüm sekmelerin beklenen başlığı üretmesine kadardır. `--settle` saniye sonra CPU süresi ve süreçlerin anonim RSS toplamı kaydedilir. Paylaşılan sayfalar birden fazla sayılabilir. Bu değer toplam fiziksel RAM değildir. Masaüstü başlatıcısı kendi profilini açar. Süreç hedefi kesin bir sınır sağlamaz. Farklı siteler ve etkileşimli kullanımda sonuçlar değişebilir.

[Tavu Sekmeler 0.2.1](docs/chrome-v2.md) ayrı, deneysel bir uzantıdır. Kaynakları `tabs/` klasöründedir. Chrome uzantılarında geliştirici moduyla klasörü yükleyip yalnızca istediğiniz okuma sitelerine izin verebilirsiniz. Etkin, sabitlenmiş, sesli, gizli gezinme ve algılanan form içeren sekmeler için korumalar vardır. Yeniden yükleme kaydedilmemiş sayfa durumunu kaybettirebilir. Uzun deneyde belirgin bir bellek kazancı doğrulanmadı. Otomatik kurulmaz.

Sunucularda sınırlı bir iş yükü çalıştıran test istemcisi verin.

```bash
./tavu optimize -o servis --probe example/probe.py --warmup-ms 150 --tree-ms 20 -- node example/server.cjs
```

Sunucu ön planda kalmalı. Her iki süreç `TAVU_RUN_DIR`, istemci ayrıca `TAVU_PID` alır. Girdi dizileri istemciye gider. İstemci yanıtları doğrulayıp kararlı bir çıktı üretmeli. Tavu istemcinin süresini, sunucunun başlangıç dahil CPU süresini ve süreç ağacının örneklenmiş tepe PSS değerini ölçer. Ardından deney süreç gruplarını kapatır.

## Diğer araçlar

```bash
./tavu profile --report cpu.json -- example/rows.cjs 16000
./tavu analyze --jobs 2 python3 bash gcc --report tarama.json
./tavu analyze --reuse tarama.json /usr/bin/sort --report ikinci.json
./tavu compare ./eski ./yeni --cases example/cases.json --report karsilastirma.json
./tavu report tarama.json sonuc/report.json -o ozet.html
./tavu ./program -o program.tavu
./tavu modul.wasm -o kucuk.wasm
./tavu wasm modul.wasm --runner example/wasm-runner.cjs --cases example/wasm-cases.json -o deneme.wasm
```

`profile` desteklenen Node.js, Bun ve Python betiklerinde işlev maliyetlerini ayrı koşuda toplar. `analyze` kısa geri dallanmalarda kopyalama, bellek ayırma ve benzeri çağrı bölgelerini sayar. Statik tarama bir çağrının çalıştığını veya hatalı olduğunu göstermez. `--reuse` için kendi güvenilir tarama raporunuzu kullanın.

`analyze --jobs N` aynı anda en fazla N dosya inceler (1–32, varsayılan 1). Raporlar girdi sırasını korur. Aynı içeriğe sahip ELF dosyaları ilk başarılı taramayı paylaşır. Her ek iş CPU ve bellek kullanımını artırabilir. Tek büyük x86-64 ELF için `--jobs 2` uygun bir işlev sınırı bulursa çözümlemeyi ikiye böler. Linux’ta uygun girdiler için en fazla 64 MiB bellek dosyası, daha büyük girdiler için geçici disk alanı kullanır. [Koşullar ve ölçümler](docs/derleme.md#tek-elf-dosyasını-iki-işle-çözümleme).

Doğrudan ELF dönüşümü varsayılan olarak hedefi çalıştırmaz. WebAssembly için çalıştırıcı verilmezse yapısal testten geçen en küçük modül seçilir. Boyut, hız ve RAM farklı hedeflerdir. `binary --auto`, `memory` ve `tune` tek hedefli seçim kullanır. Ayrıntılar [ELF, CMake ve Chromium kılavuzunda](docs/derleme.md).

Ubuntu'da ihtiyaca göre `bolt-18 elfutils`, `binaryen wabt`, `cmake g++ make`, `openjdk-21-jdk` veya `llvm-18 qemu-user-static gcc-aarch64-linux-gnu` kurulabilir. Araçlar pakete dahil değildir. JavaScript çözümleyicisi Acorn ve lisansı `tavu_core/vendor/` içindedir.

## Geliştirme ve ölçümler

[On açık kaynak projesinde profil ile hızlandırma](docs/ekosistem.md) doğrulanan ve elenen değişiklikleri ham ölçümlerle birlikte sunar.

```bash
python3 scripts/native.py
python3 -m unittest discover -s tests -v
node --test tests/*.test.mjs
python3 scripts/build.py
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
```

Yardımcılar GCC ve G++ ile derlenir. `CC` ve `CXX` ile derleyiciyi değiştirebilirsiniz. `TAVU_BACKEND=python` yerel yardımcıları kapatır. Son komut Python yorumlayıcısını içeren `dist/tavu-linux` paketini oluşturur. Standart paketleme `dist/tavu`, `dist/tavu-tabs.zip` ve kaynak arşivi `tavu.tar.gz` üretir. [Deneylerin yürütülmesi ve sınırları](docs/deneyler.md) ile [ham ölçümler](benchmarks/) kaynak arşivindedir.

İki paket hazır olduğunda `python3 scripts/check_release.py` geçici dizinde çalıştırma, çıktı karşılaştırma, değişmiş raporu reddetme ve arşiv içeriği kontrollerini yapar. Sonuçta üretilen listeyi proje kökünde `sha256sum -c dist/SHA256SUMS` ile denetleyebilirsiniz.
