# Tavu

Tavu bir program için daha hızlı ve daha az bellek kullanan bir çalıştırma biçimi arar. Linux üzerinde çalışır. Kodu başka bir dile taşımanız gerekmez. [Ölçüm raporunda](docs/sonuclar.html) başarılı ve başarısız denemelerin sonuçlarını inceleyebilirsiniz.

## Kodu nereden okumalı?

1. [Komut satırı](tavu.py) istenen işlemi seçer.
2. [Optimizasyon motoru](tavu_core/optimize.py) programı tanır, adayları üretir ve seçimi yapar. `combinations` birleşik sürümleri önerir. `joint_choice` ölçümler üzerinden karar verir.
3. [Ölçüm](tavu_core/measure.py) süre, CPU, RSS ve isteğe bağlı PSS verilerini toplar. [Tarayıcı deneyi](tavu_core/chromium.py) ayrı bir ölçüm yolu kullanır.
4. [ELF işleme](tavu_core/bolt.py), [Python](tavu_core/source.py) ve [JavaScript](tavu_core/js_rewrite.mjs) dönüşümleri farklı adayların nasıl üretildiğini gösterir.
5. [Birleşik aday testleri](tests/test_combinations.py) ile [deney notları](docs/deneyler.md) sonuçların nasıl doğrulandığını açıklar.

## İlk deneme

Linux, Python 3.11+, GNU time ve binutils gerekir. JavaScript örneği için Node.js de kurulu olmalı. Ubuntu 24.04 üzerinde temel paketleri `sudo apt install python3 time binutils nodejs` ile kurabilirsiniz. Kaynak arşivinde `./tavu`, tek dosyalı dağıtımda `./dist/tavu` kullanılır. İndirilen dosyanın çalıştırma izni yoksa `chmod +x` verin.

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
| Node.js, Python, Java | V8 seçenekleri, Python bellek ayırıcısı ve JVM derleme veya çöp toplama seçenekleri. |
| Derlenmiş Linux ELF | glibc ayarları, OpenMP bağımlılığı veya OMP_NUM_THREADS işareti varsa daha küçük iş parçacığı grupları, LLVM BOLT varsa makine kodunun yeniden düzenlenmesi. |
| Chrome veya Chromium | Argümansız tarayıcı komutunda geçici profillerle yerel sekme testi ve iki farklı oluşturucu süreç hedefi. |
| Diğer komutlar | Standart akışları karşılaştırılabilen ön plan görevlerinde glibc ayarlarını ölçebilir. Her program bu ayarları kullanmaz. |

`--no-source` kaynak değişikliğini, `--no-bolt` makine kodu değişikliğini kapatır. BOLT veya betik dönüştürücüsü uygulanamıyorsa diğer seçenekler ölçülebilir. Yerel modül bağımlılıkları olan, 4 MiB'ı geçen veya uygun kalıbı bulunmayan betikler yeniden yazılmayabilir. Dinamik dil özellikleri ve değişen dosya yolları davranışı etkileyebilir. Windows PE ve macOS Mach-O dönüşümü yoktur.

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

`./tavu inspect ./program` komutu hedefi çalıştırmadan ELF bilgilerini gösterir. Tavu 0.6, sembolleri silinmiş programların `.gnu_debuglink` kaydını okuyabilir. Ayrı dosya başka bir klasördeyse `./tavu optimize --symbols ./arsiv/program.sym -o sonuc -- ./program veri.txt` kullanın. Sembol dosyası olmadan BOLT tarafından değiştirilebilen işlev sayıları da raporlanır. [Ayrıntılı kullanım](docs/derleme.md).

## Karar nasıl verilir?

Her `--cases` girdisi komutun sonuna eklenecek JSON dizisidir. Örneğin `[["11000"],["16000"]]`. `--verify-cases` aynı biçimde yalnızca doğruluk kontrolüne ayrılan farklı girdileri alır. Olağan komutlarda her çalıştırma başarılı olmalı, standart çıktı ve hata akışlarının SHA-256 özetleri eşleşmelidir. Çıktısı boş bir girdi varsa Tavu özgün sürümü korur. Aynı çıktı tüm davranışların eşleştiğini kanıtlamaz.

Varsayılan 7 tekrar, alt sınır 3. Sıra her turda değişir. Bir aday her ölçüm girdisinde şu koşulları sağlamalıdır.

1. Medyan geçen süre ve medyan bellek ayrı ayrı en az %3 azalmalı.
2. Medyan CPU süresi artmamalı.
3. Eşleştirilmiş koşuların en az üçte ikisinde hem süre hem bellek düşmeli.

Birden fazla aday geçerse süre ve bellek oranlarının çarpımının girdiler üzerindeki geometrik ortalaması en düşük olan seçilir. Eşikler istatistiksel güvence sağlamaz. Kısa işlerde başlatma masrafı belirleyici olabilir. Farklı girdiler, sürümler, donanım ve arka plan yükü sonucu değiştirebilir.

Varsayılan bellek ölçüsü GNU time tepe RSS değeridir. Alt süreçlerin eşzamanlı toplamı için `--tree-ms 20` ile Linux /proc üzerinden PSS örnekleyebilirsiniz. Kısa tepe noktaları kaçabilir. İzin kısıtları varsa ölçüm durabilir.

## Tarayıcı ve sunucular

Tarayıcı deneyinde Chrome otomasyon kanalı ile başsız çalışır. Yerel sayfalar için ayrı geçici profiller kullanılır. Testin süresi başlatmadan tüm sekmelerin beklenen başlığı üretmesine kadardır. `--settle` saniye sonra CPU süresi ve süreçlerin anonim RSS toplamı kaydedilir. Paylaşılan sayfalar birden fazla sayılabilir. Bu değer toplam fiziksel RAM değildir. Masaüstü başlatıcısı kendi profilini açar. Süreç hedefi kesin bir sınır sağlamaz. Farklı siteler ve etkileşimli kullanımda sonuçlar değişebilir.

`tabs/` ayrı, deneysel bir uzantıdır. Chrome uzantılarında geliştirici moduyla klasörü yükleyip yalnızca istediğiniz okuma sitelerine izin verebilirsiniz. Etkin, sabitlenmiş, sesli, gizli gezinme ve algılanan form içeren sekmeler için korumalar vardır. Yeniden yükleme kaydedilmemiş sayfa durumunu kaybettirebilir. Uzun deneyde belirgin bir bellek kazancı doğrulanmadı. Otomatik kurulmaz.

Sunucularda sınırlı bir iş yükü çalıştıran test istemcisi verin.

```bash
./tavu optimize -o servis --probe example/probe.py --warmup-ms 150 --tree-ms 20 -- node example/server.cjs
```

Sunucu ön planda kalmalı. Her iki süreç `TAVU_RUN_DIR`, istemci ayrıca `TAVU_PID` alır. Girdi dizileri istemciye gider. İstemci yanıtları doğrulayıp kararlı bir çıktı üretmeli. Tavu istemcinin süresini, sunucunun başlangıç dahil CPU süresini ve süreç ağacının örneklenmiş tepe PSS değerini ölçer. Ardından deney süreç gruplarını kapatır.

## Diğer araçlar

```bash
./tavu profile --report cpu.json -- example/rows.cjs 16000
./tavu analyze --reuse tarama.json /usr/bin/sort --report ikinci.json
./tavu compare ./eski ./yeni --cases example/cases.json --report karsilastirma.json
./tavu report tarama.json sonuc/report.json -o ozet.html
./tavu ./program -o program.tavu
./tavu modul.wasm -o kucuk.wasm
./tavu wasm modul.wasm --runner example/wasm-runner.cjs --cases example/wasm-cases.json -o deneme.wasm
```

`profile` desteklenen Node.js ve Python betiklerinde işlev maliyetlerini ayrı koşuda toplar. `analyze` kısa geri dallanmalarda kopyalama, bellek ayırma ve benzeri çağrı bölgelerini sayar. Statik tarama bir çağrının çalıştığını veya hatalı olduğunu göstermez. `--reuse` için kendi güvenilir tarama raporunuzu kullanın.

Doğrudan ELF dönüşümü varsayılan olarak hedefi çalıştırmaz. WebAssembly için çalıştırıcı verilmezse yapısal testten geçen en küçük modül seçilir. Boyut, hız ve RAM farklı hedeflerdir. `binary --auto`, `memory` ve `tune` tek hedefli seçim kullanır. Ayrıntılar [ELF, CMake ve Chromium kılavuzunda](docs/derleme.md).

Ubuntu'da ihtiyaca göre `bolt-18 elfutils`, `binaryen wabt`, `cmake g++ make`, `openjdk-21-jdk` veya `llvm-18 qemu-user-static gcc-aarch64-linux-gnu` kurulabilir. Araçlar pakete dahil değildir. JavaScript çözümleyicisi Acorn ve lisansı `tavu_core/vendor/` içindedir.

## Geliştirme ve ölçümler

```bash
python3 -m unittest discover -s tests -v
node --test tests/*.test.mjs
python3 scripts/build.py
```

Paketleme `dist/tavu`, `dist/tavu-tabs.zip` ve kaynak arşivi `tavu.tar.gz` üretir. [Deneylerin yürütülmesi ve sınırları](docs/deneyler.md) ile [ham ölçümler](benchmarks/) kaynak arşivindedir.
