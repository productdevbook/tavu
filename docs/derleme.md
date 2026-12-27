# Tavu ile ELF, CMake ve Chromium

Tavu derlenmiş Linux x86-64 ve uygun ARM64 ELF programlarını LLVM BOLT ile işler. Kaynak kod gerekmez. Girdi dosyasını korur ve yeni bir çalıştırılabilir dosya üretir. Python 3.11+ gerekir.

## Hızlı başlangıç

Ubuntu 24.04 üzerinde bağımlılıkları kurun. BOLT bağımlılıkları dağıtım paketine dahil değildir.

```bash
sudo apt install python3 bolt-18 binutils time elfutils
./tavu ./program -o ./program.tavu
```

Varsayılan işlem hedef programı çalıştırmaz. BOLT makine kodunu inceler, gereksiz dallanmalar ve atlamalar gibi yerel optimizasyonları uygular. Dosya boyutu artabilir. Mevcut çıktı dosyasının üzerine yazılmaz.

### macOS ve Windows programlarını inceleme

Kaynak dizinindeki `tavu.py inspect` komutu x86-64 ve ARM64 programların başlıklarını hedefi çalıştırmadan okur. macOS için 64 bit Mach-O ve evrensel Mach-O, Windows için PE32+ desteklenir. Bu inceleme için Python 3.11+ yeterlidir.

macOS örneği

```bash
python3 tavu.py inspect /bin/ls
```

Windows PowerShell örneği

```powershell
python tavu.py inspect "$env:SystemRoot\System32\cmd.exe"
```

JSON çıktısında `format` dosya biçimini, `bytes` dosya boyutunu, `architectures` bulunan mimarileri gösterir. Birden çok mimari varsa `arch` değeri `universal` olur. `blocked` alanı bu biçimlerde BOLT dönüşümünün neden kullanılamadığını açıklar. Başlık incelemesi dosyanın çalışabilirliğini doğrulamaz. Linux ELF raporunun alanları değişmez.

### Kod bölümlerini karşılaştırma

`images` dizisi PE32+ ve tek mimarili Mach-O programları için bir kayıt, evrensel Mach-O için her dilime ayrı bir kayıt içerir. Aynı mimarinin birden fazla dilimi olabilir. Her kayıtta `arch` mimariyi, `code_sections` kod içeren bölümleri gösterir. Bölümün `name` alanı başlıktaki kısa adı, `file_bytes` alanı dosyada kapladığı bayt sayısıdır. PE boyutuna hizalama dolgusu da dahildir.

| Biçim | Sembol tablosu | Ek bilgi |
| --- | --- | --- |
| Mach-O | `symbol_records` | `function_starts_bytes` işlev başlangıç tablosunun bayt sayısıdır. |
| PE32+ | `coff_symbol_records` yardımcı kayıtları da içerir. | `exception_directory_bytes` başlıkta bildirilen özel durum dizini boyutudur. |

İki alan, tablo boyutunu yorumlamayı kolaylaştırır.

- Mach-O için `function_starts_records`, her dilimin `LC_FUNCTION_STARTS` tablosundaki sıfırdan farklı ULEB128 farklarını sayar. Sonlandırıcı ve dolgu sayılmaz. 4 MiB'ı aşan, sonlandırıcısı eksik veya 64 bit sınırını aşan tablolarda sonuç `null` olur.
- PE32+ için `exception_directory_records`, özel durum dizininin boyutundan hesaplanan kayıt sayısıdır. Kayıt genişliği x64 için 12, ARM64 için 8 bayttır. Dizin tek bir bölümün dosyadaki verisine sığmıyorsa veya boyutu tam kayıtlara bölünmüyorsa sonuç `null` olur. Kayıtların içeriği doğrulanmaz.

Tablo yoksa veya boyutu sıfırsa ilgili sayı sıfırdır. Bu değerlerden işlev sayısı veya çalışma süresi çıkarılamaz. Örneğin COFF sembolleri silinmiş bir programda kayıt sayısı sıfır olsa da kod bölümleri görülebilir. İnceleme her Mach-O diliminde en fazla 4096 yükleme komutu, 4 MiB komut verisi ve 4096 kod bölümü okur.

### Toplu inceleme

```bash
python3 tavu.py analyze ./program.exe ./mac-program --report tarama.json
python3 tavu.py report tarama.json -o tarama.html
```

`analyze` aynı raporda PE32+ ve Mach-O programlarını listeleyebilir. Her mimarinin kod bölümlerinin dosyadaki boyutları toplanır ve `images[].code_section_bytes` alanına yazılır. Evrensel bir programın dilimleri ayrı gösterilir. Boyutlara dolgu baytları da girebilir.

Çevrimdışı HTML raporunda Mach-O ve PE32+ sonuçları ayrı bir tabloda gösterilir. Kod boyutuna tıklayarak o mimarinin bölümlerini büyükten küçüğe sıralı görebilirsiniz. Çizgi (—) bir değerin o biçimde bulunmadığını veya sayım yapılamadığını, sıfır ise kaydın bulunmadığını gösterir.

Bu dosyalarda `scanner` değeri `headers` olur. Komutlar çözümlenmediği için `static_counts` üretilmez. ELF çağrı istatistikleri ve `--reuse` yalnızca ELF girdilerini kapsar.

### İki derlemenin boyutlarını karşılaştırma

```bash
python3 tavu.py analyze eski/program.exe eski/mac-program --report eski.json
python3 tavu.py analyze yeni/program.exe yeni/mac-program --report yeni.json
python3 tavu.py report --size-diff eski.json yeni.json -o fark.html
```

İlk tablo, ikinci rapordaki boyuttan ilk rapordaki boyutu çıkarır. ELF, PE32+ ve Mach-O için dosya boyutunu bayt cinsinden gösterir. ELF için ayrıca taranan `.text` bölümünün, PE32+ ve Mach-O için mimari başına kod bölümlerinin boyutunu verir. Kod boyutu dosya boyutuna dahildir. Boyut farkı hızlanmayı kanıtlamaz.

ELF analizinde `text_bytes` alanı, `readelf -SW` çıktısındaki tek bir `.text` PROGBITS bölümünün boyutudur. Diğer çalıştırılabilir bölümler bu sayıya dahil değildir. Örneğin iki dosya diskte aynı boyutta olsa bile `.text` bölümlerinin boyutu farklı olabilir. Eski raporlarda ölçüm yoksa veya mimariler farklıysa aynı programın yalnızca dosya boyutu karşılaştırılır. Eski bir ELF raporunu `analyze --reuse` ile kullanırken eksik alan, komutlar tekrar taranmadan tamamlanır.

Dosyalar ad ve biçime göre, kod bölümlerinin toplamları ayrıca mimariye göre eşleşir. Girdilerin sırası değişebilir. Ad değişikliği kaldırma ve ekleme olarak görünür. Aynı raporda tekrarlanan dosya veya mimari anahtarları ile analiz hataları karşılaştırmayı durdurur. Her iki raporda da en az bir derlenmiş program gerekir.

### Sembolleri silinmiş programlar

Tavu, programdaki `.gnu_debuglink` adını ve `program.debug` adını önce programla aynı dizinde ve bu dizinin `.debug/` alt klasöründe arar. Sistem dizini `/usr/lib/debug/.build-id/` de taranır. İnternetten otomatik indirme yapmaz. Eşleşen Build ID gerekir. Bir GNU debuglink kaydı varsa CRC32 de eşleşmelidir. Bunlar dosya eşleştirme kontrolleridir. Yalnızca güvendiğiniz dosyaları ve dizinleri kullanın.

```bash
./tavu inspect ./program
./tavu ./program --symbols ./arsiv/program.debug -o ./yeni
./tavu profile --symbols ./arsiv/program.debug -- ./program veri.txt
./tavu optimize --symbols ./arsiv/program.debug -o deneme -- ./program veri.txt
```

Açıkça verilen uyumsuz sembol dosyası çalıştırma öncesinde reddedilir. Otomatik aramada eşleşmeyen dosya atlanır. Tavu `eu-unstrip` ile geçici bir kopyada sembolleri birleştirir. Ayrı dosya `.rela.text` içeriyorsa profil çıkarma ve ARM64 dönüşümü için de kullanılabilir. Bu tablo her sembol paketinde bulunmaz. `inspect` komutunda `relocations` asıl programı, `debug_relocations` bulunan sembol dosyasını gösterir.

Ayrı sembol bulunmazsa `.eh_frame` içeren dosyalarda BOLT'un deneysel `--allow-stripped` yolunu dener. BOLT bu modda işlev değiştirdiğini bildirmezse işlem durur. Tüm işlevler bulunamayabilir veya yanlış tanınabilir. Çıktıyı dağıtmadan önce programın kendi testlerini çalıştırın.

### Ölçüm ve otomatik seçim

Yalnızca güvendiğiniz, tekrarlı çalıştırılması güvenli ve kendiliğinden sonlanan programlarda ölçüm yapın. Tavu bir izolasyon ortamı sağlamaz. Programların dosya, ağ ve diğer yan etkileri her çalıştırmada tekrarlanır.

```bash
./tavu /usr/bin/sort --best --arg=-n --arg sayilar.txt -o ./sort.secim
./tavu ./program --bench --arg veri.txt -o ./program.test
./tavu ./program --profile --arg veri.txt --runs 9 -o ./program.profil
```

- `--best` hem ölçüm yapar hem de önerilen sürümü hedefe yazar. Kazanç yetersizse özgün dosyanın kopyasını verir. Profil çıkarma ile birlikte kullanılabilir. Ölçüm için tekrarlanabilir standart çıktı gerekir.
- `--bench` özgün programı ve adayı dönüşümlü çalıştırır. `--profile` ayrıca geçici bir ölçüm sürümü çalıştırıp sık kullanılan kodu yeniden yerleştirir. Standart girdi için --stdin ile dosya verilebilir. Her argüman için ayrı `--arg` kullanın. Örneğin `--arg=--help`.
- `--goal cpu_seconds` varsayılandır. `seconds` geçen süreyi, `peak_kib` tepe RSS değerini hedefler. Varsayılan 7 ölçümün medyanı alınır. Tavu, hedefte en az %3 iyileşme ve diğer ölçümlerde en fazla %5 gerileme görürse adayı önerir. Bu eşikler istatistiksel güvence sağlamaz.
- `recommended` alanındaki `release` özgün programı, `bolt` yeni dosyayı belirtir. `--best` verilmediğinde yavaş çıksa da aday ayrı kaydedilir. Başarısız çıkış, program başına 120 saniyelik zaman aşımı (`--timeout`) veya farklı standart çıktı durumunda aday kaydedilmez. Çıktı özeti yalnızca verilen girdiyi kontrol eder. Dosya değişikliklerini ve uygulama davranışının tamamını doğrulamaz.
- Ölçüm kısa işlemlerde gürültülüdür. CPU zamanı ölçüm aracının giderini de içerir. Tepe RSS çok süreçli tarayıcının toplam belleğini göstermez. Geçici dizinden çalıştırmak, kendi konumuna göre kütüphane veya veri bulan programları etkileyebilir.
- Windows PE, macOS Mach-O, 32 bit ARM ve setuid/setgid desteklenmez. ARM64 için .rela.text gerekir. Yabancı mimarilerde yalnız statik dönüşüm yapılır. Profil modu hem `.symtab` hem de `.rela.text` gerektirir. BOLT bazı fonksiyonları atlayabilir. Özgün programın testlerini yeni dosyada da çalıştırın.

### Birden çok adayı karşılaştırma

`--auto` özgün programı ve adayları tekrar tekrar çalıştırır. Yalnızca güvendiğiniz, tekrarlı çalıştırılması güvenli programlarda kullanın.

```bash
./tavu ./program --auto --arg veri.txt -o ./program.secim
printf '%s\n' '[["-n","sayilar.txt"],["-r","sayilar.txt"]]' > girdiler.json
./tavu /usr/bin/sort --auto --cases girdiler.json -o ./sort.secim2
```

Her iç dizi bir çalıştırmanın komut satırı argümanlarıdır. Dosya yolları mevcut çalışma dizinine göredir. Argümansız test için `[[]]` kullanın. `--cases` ve `--arg` birlikte kullanılamaz.

- `bolt` yerel makine kodu düzenlemelerini dener. `inline` ayrıca küçük fonksiyonları çağrıldıkları yere yerleştirmeyi, sabit veriye erişimi ve yığın erişimlerini iyileştirmeyi dener.
- `profile` yalnızca uygun sembol ve yer değiştirme tabloları varsa tüm ölçüm girdileriyle eğitilir. Birden fazla girdi için `merge-fdata` gerekir. Seçim tüm girdileri kapsar.
- Her adayın her girdideki hedef medyanı özgün programın medyanına bölünür. Bu oranların eşit ağırlıklı ortalaması en fazla 0,97 olmalı. Herhangi bir girdide CPU, süre veya tepe RSS %5'ten fazla artarsa aday elenir. En düşük ortalamayı sağlayan uygun aday yazılır. Aday kalmazsa özgün dosya kopyalanır.
- Hata veren veya farklı standart çıktı üreten adaylar elenir. Özgün programın çıktısı değişirse işlem durur. Her koşunun ham ölçümleri, medyanlar, dosya boyutları ve seçim sonucu varsayılan olarak çıktı yoluna `.json` eklenerek kaydedilir. Farklı bir yol için `--report` verin. Rapor ve çıktı yolları yeni olmalıdır.
- 2 MiB altındaki dosyalarda BOLT için normal sayfa hizalaması kullanılır. Dosya boyutu seçim ölçütü değildir.

## Deneme

```bash
sudo apt install g++ cmake make
g++ -O2 -Wl,--emit-relocs example/*.cpp -o counter
./tavu ./counter --profile --arg 37
./counter.tavu 37
./tavu ./counter --auto --cases example/cases.json -o ./counter.secim
python3 -m unittest discover -s tests -v
```

### Otomatik seçim ölçümleri

`benchmarks/counter.json` örneğinde 7 koşunun medyan CPU süresi 37 girdisinde 148,0 ms'den 72,2 ms'ye, 812 girdisinde 141,2 ms'den 82,5 ms'ye düştü. `inline` seçildi. Tepe RSS 7424 KiB kaldı. Dosya boyutu 18.600 bayttan 31.472 bayta çıktı. Bu örnek çok sayıda küçük fonksiyon çağrısı içeriyor.

`benchmarks/sort.json` için Ubuntu 24.04 üzerindeki /usr/bin/sort, 250.000 sayı satırında `-n` ve `-r` ile denendi. Tavu özgün sürümü seçti. Girdiyi aynı sırayla üretmek için aşağıdaki kodu kullanabilirsiniz.

```bash
python3 - <<'PYTHON' > sayilar.txt
import random
rng = random.Random(12)
for _ in range(250000):
    print(rng.randrange(10**8))
PYTHON
```

### Tek adayla örnek ölçüm

Ubuntu 24.04 x86-64 üzerinde 250.000 rastgele sayı satırı, 7 ölçüm, varsayılan CPU hedefi. `grep` sembolsüz işlendi. `sort` ve `gzip` için aynı derlemenin ayrı sembolleri kullanıldı. Tüm standart çıktılar eşleşti.

| Komut | Özgün CPU (ms) | Aday CPU (ms) | Özgün / aday RSS (KiB) | Öneri |
|---|---:|---:|---:|---|
| grep -c 12 | 8,24 | 8,30 | 2432 / 2432 | Özgün |
| sort -n | 193,47 | 193,25 | 20864 / 20736 | Özgün |
| gzip -cn | 177,87 | 179,13 | 1664 / 1920 | Özgün |

Bu örneklerde belirgin CPU kazancı görülmedi. Tek bir iş yükü diğer kullanımları temsil etmeyebilir.

## Kaynak koddan derleme

```bash
./tavu tune example counter counter --arg 37 --out deneme
./deneme/best 37
```

Parametreler CMake projesi, hedef adı ve derleme dizinindeki çalıştırılabilir dosya yoludur. GCC ile -O3, profil destekli -O3 ve LTO, ayrıca -Os ve LTO ölçülür. Yeni bir çıktı dizini kullanın. Sonuçlar report.json dosyasına yazılır. Bu mod da programı tekrar tekrar çalıştırır.

## Chromium

Hazırlanmış bir Chromium src deposu ve depot_tools gerekir. [Linux derleme kılavuzu](https://chromium.googlesource.com/chromium/src/+/main/docs/linux/build_instructions.md) ortam gereksinimlerini açıklar.

```bash
./tavu chromium /yol/src check
./tavu chromium /yol/src build --jobs 2
./tavu chromium /yol/src undo
```

`build` yamayı uygular ve out/Tavu/chrome hedefini derler. Yalnızca yama için `apply` kullanın. Derleme başarısız olsa bile yama kalır. `undo` kaynak değişikliğini geri alır.

Masaüstünde Bellek Tasarrufu açıkken her 30 saniyede yüklü ve boşta olan gizli sekmeler sayılır. Altı üzerindeki sekmeler için Chromium'un izin verdiği en eski en fazla dört sekme bellekten çıkarılır. Tekrar açıldığında sayfa yeniden yüklenebilir. Korumalı, yeni gizlenmiş ve yüklenmekte olan sekmeler yüzünden hedef aşılabilir. Chromium'un mevcut zamanlayıcıları ayrıca çalışır.

Yama 4cb81f66587504ba944af308d98bd9d21b2cb335 sürümünün iki kaynak dosyasında uygulama ve geri alma testinden geçti. Seçim metodu sahte Chromium nesneleriyle sınandı. Tam Chromium derlemesi ve tarayıcı performansı doğrulanmadı.

[BOLT belgeleri](https://github.com/llvm/llvm-project/blob/main/bolt/README.md)

### Linux x86-64 tarayıcı deneyi

Namespace üzerinde Ubuntu 24.04 ve GCC 13.3 ile Python 3.12.3 çalıştırılabilir
dosyasının `.text` bölümünü taradık (772.350 komut). Aday okuyucu 64 KiB
bloklar kullanıyor ve yalnızca blokları aşan satırları birleştiriyor.
Her seride bir ısınma turundan sonra çalışma sırasını değiştirerek sekiz tur
ölçtük. Her yöntemde tarayıcıların çıktıları bayt düzeyinde aynıydı.

| Medyan süre (ms) | Mevcut -O3 | Aday -O3 |
| --- | ---: | ---: |
| Hazır metin, seri 1 | 37,76 | 23,08 |
| Hazır metin, seri 2 | 34,27 | 22,33 |
| objdump ile, seri 1 | 395,43 | 403,36 |
| objdump ile, seri 2 | 376,14 | 382,98 |

Hazır metinde süre %35–39 azaldı. Ancak objdump ile birlikte ölçülen
medyan süre iki seride de %1,8–2,0 arttı. Örnekler örtüşüyor ve bu tek
girdide toplam sürede kazanç gösterilemedi. Bu yüzden mevcut okuyucuyu
koruduk. Mevcut tarayıcıda `-Os` seçeneği `-O2` ile karşılaştırıldığında
dosyayı 26.856 bayttan 23.256 bayta indirdi ancak hazır metnin taranması
yaklaşık iki kat sürdü. Derleme seçeneklerini değiştirmedik.

[Ham ölçümler](../benchmarks/scanner-blocks.json) ayrıca 100 adet
`/bin/true` çağrısının toplam süresini içerir. Deneyi tekrarlamak için
`bef6cdc` sürümündeki kaynaklarla Python 3.11+, GCC, GNU objdump ve patch
kullanın. Aşağıdaki komutlar depo kökünde çalışır ve kaynakları değiştirmez.

```sh
(
  set -eu
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  git show bef6cdc:native/core.cpp > "$work/base.cpp"
  patch -o "$work/candidate.cpp" "$work/base.cpp" < benchmarks/scanner-blocks.patch
  python3 scripts/bench_scanner_blocks.py "$work/candidate.cpp"
)
```

Araç karşılaştırma için çalışma dizinindeki `native/core.cpp` dosyasını
kullanır. Daha yeni sürümlerde temel ölçüm bu yüzden değişebilir.

### Birden çok ELF dosyasını tarama

Namespace Linux x86-64 üzerinde 2 sanal CPU ve 4 GiB bellekle Ubuntu 24.04
içinde `python3`, `as`, `ld`, `bash`, `objdump` ve `gcc` dosyalarını birlikte
taradık. Her ayarda bir ısınma turunun ardından sıralamayı dönüşümlü
değiştirerek altı ölçüm aldık. Süreler komutun başlamasını ve JSON raporunun
yazılmasını içerir. Her koşuda terminal çıktısı ve rapor bayt düzeyinde aynıydı.

| Eşzamanlı iş | Medyan süre |
| ---: | ---: |
| 1 | 684,9 ms |
| 2 | 452,1 ms |
| 4 | 483,2 ms |

Bu altı dosyada iki iş toplam süreyi %34 azalttı. Dosyaların büyüklüğüne ve
kullanılabilir CPU sayısına göre sonuç değişebilir. Tek dosyanın iki işle çözümlenmesi aşağıda ayrıca ölçülmüştür. [Ham ölçümler ve girdi kimlikleri](../benchmarks/analyze-jobs.json)
için kullanılan deneyi depo kökünde şu komutlarla tekrarlayabilirsiniz.

```sh
python3 scripts/native.py
python3 scripts/bench_analyze_jobs.py
```

### Tek dosyada komut başlangıcı ve ELF bilgileri

`inspect` ve `analyze` yalnızca seçilen komutun seçeneklerini hazırlar.
GNU readelf ile bölüm tablosu ve derleme kimliği aynı çağrıda alınır.
`inspect` ayrıca aynı tabloyu hata ayıklama bağlantısı ve bölüm kontrolleri
için kullanır. Tablo sonu tanınmazsa bilgiler ayrı sorgulanır.

Namespace üzerinde Ubuntu 24.04 x86-64 ve 2 sanal CPU ile iki seri ölçtük.
Aşağıdaki değerler Python sürecinin başlamasından komutun çıkışına kadar
geçen medyan süreyi milisaniye olarak gösterir.

| Komut | Önce (1) | Sonra (1) | Önce (2) | Sonra (2) |
| --- | ---: | ---: | ---: | ---: |
| `inspect /usr/bin/true` | 40,7 | 24,6 | 43,4 | 26,2 |
| `analyze /usr/bin/true` | 49,6 | 37,2 | 43,9 | 34,5 |
| `analyze /usr/bin/python3` | 422,6 | 404,1 | 439,2 | 421,2 |

Her seride bir ısınma turundan sonra eski ve yeni sürümün sırasını değiştirerek
`true` için 20, Python için 6 tur çalıştırdık. Terminal çıktısı ve varsa JSON
raporu tüm turlarda aynıydı. Büyük dosyalarda makine komutlarını çözümleme
maliyeti sürdüğü için başlangıçtaki kazancın toplam süreye etkisi azalıyor.
[Ham verileri](../benchmarks/static-cli.json) üreten karşılaştırmayı aynı
yerel yardımcılarla tekrarlamak için depo kökünde çalıştırın.

```sh
(
  set -eu
  python3 scripts/native.py
  old=$(mktemp -d)
  trap 'rm -rf "$old"' EXIT
  git archive 8dc4a09 tavu.py tavu_core | tar xf - -C "$old"
  ln -s "$PWD/dist" "$old/dist"
  python3 scripts/bench_static_cli.py "$old/tavu.py"
)
```

### Tek ELF dosyasını iki işle çözümleme

`./tavu analyze --jobs 2 /usr/bin/python3` komutu, yerel tarayıcı varsa ve
x86-64 ELF dosyasının `.text` bölümü 512 KiB ile 16 MiB arasındaysa iki
GNU objdump süreci kullanmayı dener. Varsayılan tek iştir. Tek dosyada
daha yüksek iş sayısı da en fazla iki çözümleme süreci başlatır. Birden
fazla dosya verildiğinde işler dosyalara dağıtılır.

Tavu bölümün ortadaki üçte birlik kısmından bir işlev seçer. İki parçada
aynı adreste aynı etiketi ve ilk komutu bulursa yerel tarayıcı parçaları
sırayla okur. İkinci parçayı kopyalamadan ilk parçanın çağrı geçmişini
korur. Sınır doğrulanamazsa veya eski tarayıcı ikinci dosyayı desteklemiyorsa
normal taramaya döner. Linux’ta `.text` en fazla 4 MiB ise ve sistem
destekliyorsa her süreç ayrı bir anonim bellek dosyasına yazar.
Toplam üst sınır 64 MiB olarak kalır. Bir parça 32 MiB
sınırına ulaşırsa sonuç kullanılmaz ve tek geçişle yeniden taranır. Daha büyük
bölümlerde veya gerekli Python sistem çağrıları bulunmadığında iki geçici
dosya kullanılır. Kaynak kullanımı kısıtlıysa `--jobs 1` seçin.

Namespace Ubuntu 24.04 x86-64 üzerinde 2 sanal CPU ile her dosya için
bir ısınma turundan sonra çalışma sırasını değiştirerek altı tur ölçtük.
Medyan süreler komut başlangıcı ve JSON raporunun yazılmasını içerir.

| Dosya | 1 iş | 2 iş | Süre azalması |
| --- | ---: | ---: | ---: |
| `/usr/bin/python3` | 446,9 ms | 261,9 ms | %41 |
| `/usr/bin/bash` | 165,0 ms | 109,4 ms | %34 |

İki dosyanın da çözümleme metni, konsol çıktısı ve JSON raporu birebir
eşleşti. Yerel Linux ölçümünde süreler daha değişkendi ve medyan süreler
sırasıyla %19 ve %6 azaldı. [Ham ölçümler](../benchmarks/objdump-ranges.json)
için kullanılan karşılaştırmayı depo kökünde tekrarlayabilirsiniz.

```sh
python3 scripts/native.py
python3 scripts/bench_analyze_jobs.py /usr/bin/python3
python3 scripts/bench_analyze_jobs.py /usr/bin/bash
```

### Paralel çözümlemede geçici yazma maliyeti

Namespace Ubuntu 24.04 x86-64 üzerinde 2 sanal CPU ile `957a640` sürümünü
ve bellek dosyası kullanan sürümü aynı yerel yardımcıyla karşılaştırdık.
Her ikisinde de `analyze --jobs 2` kullandık. Rapor yazmadan her komutu üç
kez çalıştırıp `os.wait4` ile dosya sistemi çıkış sayacını (`ru_oublock`)
okuduk. Her tekrarda Python için 84.992, Bash için 27.792 olan sayaç yeni
sürümde sıfırdı. Bu ölçüm, sistemin toplam bellek kullanımını veya takas
alanına yapılan yazmaları göstermez.

Ayrı iki seride birer ısınma turundan sonra çalışma sırasını değiştirerek
sekizer kez JSON raporu ürettik. Konsol ve rapor çıktıları her turda aynıydı.
Ayrıca birleştirilmiş metinleri tek geçişli objdump çıktısıyla karşılaştırdık.

| Girdi | 1. seri önce / sonra (ms) | 2. seri önce / sonra (ms) |
| --- | ---: | ---: |
| `/usr/bin/python3` | 258,1 / 246,2 | 262,8 / 265,2 |
| `/usr/bin/bash` | 128,3 / 123,0 | 127,0 / 129,7 |

[Ham ölçümlerde](../benchmarks/objdump-buffer.json) süre kazancı iki seride
tekrarlanmadı. Değişikliğin ölçülen yararı geçici dosya yazımının azalmasıdır.

### İki parçayı doğrudan okuma

Yerel tarayıcı iki dosyayı 64 KiB bloklarla okur. İkinci dosyada başlığı
ve çakışan komutları atlamak için başlangıç konumunu Python ayarlar.
Tek geçişli tarama satır satır okumaya devam eder.

Namespace Ubuntu 24.04 x86-64 üzerinde 2 sanal CPU ile `f29543d` sürümünü
ve yeni sürümü kendi yerel yardımcılarıyla karşılaştırdık. Bir ısınma
turundan sonra sürümlerin sırasını değiştirerek sekiz tur ölçtük.
Konsol çıktısı ve JSON raporu her turda bayt düzeyinde eşleşti.

| İki iş, medyan süre | 1. seri önce / sonra | 2. seri önce / sonra |
| --- | ---: | ---: |
| `/usr/bin/python3` | 240,7 / 223,3 ms | 259,5 / 228,9 ms |
| `/usr/bin/bash` | 105,7 / 102,9 ms | 115,8 / 108,0 ms |

Tek işte Python süresi iki seride %2,6 ve %0,3 arttı. Bash süresindeki
değişim iki yönde de %1’in altında kaldı. Geçici dosya yolunu ayrıca
5.200.001 baytlık yapay bir `.text` bölümüyle ölçtük. Rapor yazmadan
yapılan üç tekrarda dosya sistemi çıkış sayacı (`ru_oublock`) 48.264’ten
32.008’e düştü. [Ham ölçümler ve yapay girdinin kaynağı](../benchmarks/scan-pair.json)
iki gerçek girdiyle yapılan ölçümlerden ayrı tutulmuştur.

```sh
(
  set -eu
  old=$(mktemp -d)
  trap 'rm -rf "$old"' EXIT
  git archive f29543d tavu.py tavu_core native scripts/native.py | tar xf - -C "$old"
  (cd "$old" && python3 scripts/native.py)
  python3 scripts/native.py
  python3 scripts/bench_static_cli.py "$old/tavu.py" --jobs 1
  python3 scripts/bench_static_cli.py "$old/tavu.py" --jobs 2
)
```
