# Derlenmiş Linux programlarını küçültme

`compact` bir ELF programından statik sembolleri ve hata ayıklama bilgilerini ayıklayarak dağıtım kopyası oluşturur. Hedefi çalıştırmaz. Özgün dosya korunur. İki kopyayı bir arada tutmak diskte ek alan gerektirir.

```bash
./tavu compact ./program -o ./program-small
./tavu compare ./program ./program-small --arg veri.txt --tree-ms 10
```

İkinci komut iki programı da çalıştırır. Yalnızca güvendiğiniz programlarla kullanın. Girdiyi kendi programınıza göre seçin. Konuma bağlı kaynakları ve eklentileri ayrıca kontrol edin.

## Koruma sınırları

Linux x86-64 ve ARM64 için 64 bit küçük sonlu ELF biçimi ve `readelf` gerekir. Bölüm tablosu dosya sonundaysa Tavu hedef mimariyle uyumlu `strip --strip-all` ile geçici bir kopya oluşturur. Aşağıda açıklanan Go dosyalarını kendi içinde işler. ELF başlığında yalnızca bölüm tablosunun yeri, bölüm sayısı ve bölüm adları tablosunun indeksi değişebilir. Program başlık tablosu ve segmentlerin kalan baytları karşılaştırılır. Kopya yalnızca daha küçükse yeni dosya olarak yayımlanır. Mevcut hedefin üzerine yazılmaz.

Bölüm tablosu dosya sonunda olmayan programlar yalnızca desteklenen Go dizilimi doğrulanırsa kabul edilir. Sonuna arşiv eklenmiş dosyalar atlanır. setuid, setgid ve dosya yetenekleri taşıyan programlar atlanır. Sembolleri önceden ayıklanmış dosyada tekrar kazanç beklenmez.

Bu kontrol tüm davranışların eşdeğer olduğunu kanıtlamaz. Kendi dosyasını okuyan, dosya imzasını denetleyen veya statik sembolleri kullanan programlar etkilenebilir. Hata ayıklama, profil çıkarma ve BOLT işlemleri için özgün dosyayı saklayın. Küçük dosya tek başına daha düşük RAM veya CPU kullanımı sağlamaz.

## Node.js ve Bun deneyi

Aynı makinede kurulu çalıştırıcı ile bellek paylaşımını azaltmak için özgün ve küçültülmüş çalıştırıcılar ayrı dosyalardan çalıştırıldı. 0–3 numaralı işlemciler kullanıldı. [Üç girdi](../example/runtime-cases.json) için her sürüm yedi kez çalıştırıldı ve sıra değiştirildi. Standart çıktı ve hata akışları karşılaştırıldı. Süre ve CPU milisaniye, 10 ms aralıkla örneklenen süreç ağacı tepe PSS değeri MiB cinsindendir. Tablodaki değerler medyandır.

| Program | Özgün bayt | Küçültülmüş bayt | Kazanç |
|---|---:|---:|---:|
| Node.js v24.22.1 | 126.879.696 | 108.704.560 | %14,325 |
| Bun 1.5.0 | 159.201.928 | 159.153.848 | %0,030 |

Chrome’un 276.421.848 baytlık çalıştırıcısında ayıklanacak bölüm bulunmadı. Tavu bu dosya için kopya üretmedi.

| Ortam | Girdi | Süre (ms) | CPU (ms) | Tepe PSS (MiB) |
|---|---|---:|---:|---:|
| Node.js | 250 bin kayıt | 390,53 → 362,63 | 256,59 → 255,49 | 55,67 → 56,15 |
| Node.js | 850 bin kayıt | 966,41 → 1086,23 | 691,96 → 705,39 | 64,00 → 64,17 |
| Node.js | 12 bin satır | 679,14 → 761,89 | 439,56 → 438,31 | 92,12 → 92,73 |
| Bun | 250 bin kayıt | 155,63 → 169,01 | 130,05 → 133,34 | 38,16 → 37,81 |
| Bun | 850 bin kayıt | 471,76 → 428,17 | 335,67 → 331,96 | 44,35 → 43,67 |
| Bun | 12 bin satır | 431,55 → 415,85 | 309,34 → 312,67 | 60,22 → 59,99 |

Her hücre özgün → küçültülmüş sırasındadır. [Node.js](../benchmarks/compact-node.json) ve [Bun](../benchmarks/compact-bun.json) ölçümlerinde tüm girdilerde tutarlı bir hız ve bellek kazancı doğrulanmadı. Her iki karşılaştırmada da Tavu performans için özgün komutu önerdi.

Deneyi tekrarlamak için depo kökünde `taskset -c 0-3 scripts/bench_compact.sh yeni-deney` çalıştırın. İşlemci listesini makinenize göre düzenleyin. Betik kurulu Node.js ve Bun sürümlerini kullanır, ölçüm raporlarını saklar ve geçici kopyaları temizler.

## Go araç zinciri

Go bağlayıcısının program başlıklarından hemen sonra bölüm tablosu yazdığı dosyalarda Tavu son kısımdaki `.debug_*`, `.symtab` ve `.strtab` bölümlerini çıkarır. `.shstrtab` dosyanın tam sonunda olmalıdır. Yüklenen bölümlerin sırası ve konumu korunur. Başta bulunan eski bölüm tablosunun baytları ilk yükleme segmentinin içinde kalır. ELF başlığı dosyanın sonuna yazılan yeni tabloyu gösterir. Bilinmeyen bölümler, çakışma veya sona eklenmiş veri bulunursa bu yol kullanılmaz. Kaynak dosya ve Go kurulumu küçültme işlemi için gerekli değildir.

[Linux x86-64 ölçümlerinde](../benchmarks/go-compact.json) Go 1.27.1 ile aşağıdaki sonuçlar alındı. Araç zinciri toplamı go, gofmt, asm, cgo, compile, cover, fix, link, preprofile ve vet dosyalarını kapsar. Tablodaki ilk üç araç bu toplama dahildir.

| Dosya | Özgün bayt | Küçültülmüş bayt | Kazanç |
|---|---:|---:|---:|
| go | 17.142.188 | 15.877.296 | %7,38 |
| gofmt | 3.144.728 | 2.917.552 | %7,22 |
| compile | 28.238.898 | 26.195.120 | %7,24 |
| 10 araç toplamı | 92.651.820 | 86.200.032 | %6,96 |
| HTTP yük istemcisi | 9.861.721 | 6.694.184 | %32,12 |

`scripts/api_load.go` iki boş Go önbelleğiyle ayrı ayrı derlendi. İkinci derlemede küçültülmüş go çalıştırıcısı ve `-toolexec` üzerinden küçültülmüş asm, compile ve link kullanıldı. Sırasıyla 89, 199 ve 2 çağrı kaydedildi. Son iki çalıştırılabilir dosya `cmp` ile birebir eşleşti. Ayrıca gofmt ile go/types dizini biçimlendirildi ve çıktılar eşleşti. Kalan araçların yükleme segmentleri kontrol edildi. Her birinin tüm işlevleri sınanmadı.

Derlenen HTTP istemcisinin kendisi de küçültüldü. İki istemciyle Node.js ve Bun üzerinde toplam 64.000 ürün isteği ve ayrıca 32 sınır durumu doğrulandı. Bu testler dosya boyutu ve çıktı doğruluğunu ölçer. Çalışma süresi, CPU ve RAM hakkında sonuç çıkarılamaz.

Tekrar için Go kurulumu, Node.js, Bun ve yeni bir çalışma dizini kullanın. İkinci komut yerel test sunucuları ile ilk adımda oluşturulan istemcileri çalıştırır. Yalnızca kendi oluşturduğunuz deney dizinini verin.

```bash
scripts/bench_go_compact.sh yeni-go-deneyi
python3 scripts/check_go_compact.py yeni-go-deneyi
```

### ARM64 kontrolü

Linux ARM64 için Go 1.27.1 ile yeniden derlenen gofmt 4.190.162 bayttan 2.819.368 bayta indi (%32,72). QEMU altında iki kopyanın 1.071.084 baytlık çıktıları birbirleriyle ve x86-64 çalıştırıcısının çıktısıyla aynıydı. Bu bir emülatör doğrulamasıdır. Derleme seçenekleri ve hata ayıklama içeriği kurulu x86-64 aracıyla farklı olduğundan yüzdeler doğrudan karşılaştırılamaz.

```bash
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -trimpath -o fmt-arm64 cmd/gofmt
./tavu compact fmt-arm64 -o fmt-arm64-small
qemu-aarch64-static fmt-arm64 "$(go env GOROOT)/src/go/types" > once.txt
qemu-aarch64-static fmt-arm64-small "$(go env GOROOT)/src/go/types" > sonra.txt
cmp once.txt sonra.txt
```
