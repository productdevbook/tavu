# Derlenmiş Linux programlarını küçültme

`compact` bir ELF programından statik sembolleri ve hata ayıklama bilgilerini ayıklayarak dağıtım kopyası oluşturur. Hedefi çalıştırmaz. Özgün dosya korunur. İki kopyayı bir arada tutmak diskte ek alan gerektirir.

```bash
./tavu compact ./program -o ./program-small
./tavu compare ./program ./program-small --arg veri.txt --tree-ms 10
```

İkinci komut iki programı da çalıştırır. Yalnızca güvendiğiniz programlarla kullanın. Girdiyi kendi programınıza göre seçin. Konuma bağlı kaynakları ve eklentileri ayrıca kontrol edin.

## Koruma sınırları

Linux x86-64 ve ARM64 için 64 bit küçük sonlu ELF biçimi, `readelf` ve hedef mimariyle uyumlu `strip` gerekir. Tavu `strip --strip-all` ile geçici bir kopya oluşturur. ELF başlığında yalnızca bölüm tablosunun yeri, bölüm sayısı ve bölüm adları tablosunun indeksi değişebilir. Program başlık tablosu ve segmentlerin kalan baytları karşılaştırılır. Kopya yalnızca daha küçükse yeni dosya olarak yayımlanır. Mevcut hedefin üzerine yazılmaz.

Ek verisi olabilecek dosyaları korumak için bölüm tablosunun tam dosya sonunda olması gerekir. Bazı Go derlemeleri ve kendi içine arşiv ekleyen paketler bu koşulu sağlamaz. setuid, setgid ve dosya yetenekleri taşıyan programlar atlanır. Sembolleri önceden ayıklanmış dosyada tekrar kazanç beklenmez.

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
