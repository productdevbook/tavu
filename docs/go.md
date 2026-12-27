# Derlenmiş Go programlarında hız ve bellek

Tavu, Linux ELF dosyasındaki `.go.buildinfo` ile birlikte `.gopclntab` veya `.data.rel.ro.gopclntab` bölümlerini arar. Tanıma için `readelf` yeterlidir. Kaynak kodu ve Go kurulumu gerekmez. Bölüm adları silinmişse veya bu denetim yapılamazsa genel ELF yolu kullanılır.

```bash
./tavu optimize --no-bolt --tree-ms 10 --runs 7 -o sonuc -- ./program veri.txt
./tavu verify sonuc
```

`GOMAXPROCS` için 1, 2 ve 4 değerlerinden yalnızca sürecin kullanabildiği mantıksal işlemci sayısından küçük olanlar denenir. Bu ayar aynı anda Go kodu çalıştırabilen işlemci sayısını sınırlar. İşletim sistemindeki toplam iş parçacığı sayısı farklı olabilir. `GOGC=50` ayrı bir adaydır. Daha sık çöp toplama bellek tüketimini düşürürken CPU süresini artırabilir.

Ölçüme başlarken `GOMAXPROCS` tanımlıysa paralellik adayları, `GOGC` veya `GOMEMLIMIT` tanımlıysa çöp toplama adayı atlanır. `.dynamic` bölümü bulunmayan Go programlarında glibc ayarları ve OpenMP taraması atlanır. `--no-bolt` yalnız makine kodunu yeniden düzenleme adımını kapatır.

Seçilen ayar sonuç dizinindeki başlatıcıya yazılır. Asıl dosya değişmez. Her girdide süre ve tepe bellek medyanı en az %3 düşmeli, CPU süresi artmamalı ve eşleştirilen koşuların en az üçte ikisinde hem süre hem bellek düşmelidir. Programın çalıştığı makine veya işlemci sınırları değiştiğinde deneyi tekrarlayın.

## Gerçek Go araçlarıyla deney

Linux x86-64 üzerinde Go 1.27.1 ile çalışıldı. Görevler 0–3 ve 6–9 numaralı mantıksal işlemcilerle sınırlandı. Bu yerel makinede başka işler de çalışıyordu. Örnekleme aralığı 10 ms idi. Deneyler makine kodu değişikliklerini kapattı. Tablodaki hücrelerde özgün → aday medyanları yer alır.

- [gofmt](../benchmarks/go-format.json) ile net/http ve encoding/json dizinleri yedişer tur biçimlendirildi. go/types yalnızca doğrulamada kullanıldı. Kaynak dosyalarına yazılmadı.
- [Go derleyicisinde](../benchmarks/go-compile.json) encoding/json ve go/types beşer tur derlendi. unicode yalnızca doğrulamada kullanıldı. Bağımlılıkların derlenmesi zaman ölçümü dışında kaldı. Her koşuda standart çıktı ve hata akışlarına ek olarak nesne dosyasının SHA-256 özeti de kontrol edildi.

### GOMAXPROCS=2 karşılaştırması

| Program | Girdi | Süre (ms) | CPU (ms) | Tepe PSS (MiB) |
|---|---|---:|---:|---:|
| gofmt | net/http | 572,1 → 539,4 | 601,1 → 523,5 | 47,4 → 32,1 |
| gofmt | encoding/json | 463,3 → 547,8 | 450,0 → 410,6 | 35,7 → 25,9 |
| compile | encoding/json | 233,8 → 256,2 | 185,2 → 184,0 | 51,1 → 46,2 |
| compile | go/types | 3998,8 → 5070,8 | 3442,3 → 3399,0 | 191,9 → 173,4 |

Bu ayarda gofmt iki girdide %32,3 ve %27,5 daha az bellek kullandı. İkinci girdi %18,2 daha uzun sürdü. Derleyicinin iki girdisinde de bellek yaklaşık %9,6 düştü, süre %9,6 ve %26,8 arttı. Hiçbir aday bütün girdilerde koşulları sağlayamadı. Tavu iki programda da özgün komutu seçti. Ayrı bir kontrolde iki mantıksal işlemciye sabitlenen süreçlerde özgün ayar ve `GOMAXPROCS=2` ile üretilen üç nesne dosyası `cmp` ile karşılaştırıldı ve eşleşti.

### Tekrar çalıştırma

Aşağıdaki betikler Go kurulumu ve yeni birer sonuç dizini gerektirir. İşlemci listesini makinenize göre düzenleyin. Derleme deneyi yerel Go önbelleğindeki bağımlılıklara başvurur. Önbellek temizlenirse deneyi yeniden hazırlayın.

```bash
taskset -c 0-3,6-9 scripts/bench_go.sh go-format
taskset -c 0-3,6-9 scripts/bench_go_compile.sh go-compile
```
