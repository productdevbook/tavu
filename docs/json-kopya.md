# Yerel kayıt dizilerinde JSON kopyası

[Toplu veri örneği](../example/aggregate.cjs) her 2.048 kayıtta yeni bir dizi oluşturuyor. Ardından `JSON.parse(JSON.stringify(values))` ile diziyi kopyalıyor ve maliyetleri 512 grupta topluyor. `owned-json` kuralı bu örnekte kayıtları tekrar kullanmayı deniyor. Üretilen son JSON çıktısı korunuyor.

## Ne zaman uygulanır?

Tavu önce sözdizimi ağacında aynı bloktaki üç ardışık adımı arar.

1. `const` ile boş bir dizi oluşturulur.
2. `for` veya `for…of` döngüsünün son deyiminde diziye yeni bir nesne eklenir. Nesne en fazla 12 benzersiz adlı veri alanı içerir. Hesaplanan anahtarlar, yöntemler, erişimciler ve yayma işlemi kapsam dışındadır.
3. Dizi, özel dönüştürücü almayan `JSON.stringify` ve `JSON.parse` ile kopyalanır. Dizi adının bu üç yer dışında kullanıldığı dosya atlanır.

Üretilen kod her grubu çalışırken denetler. Tüm alanlar metin, mantıksal değer, `null` veya negatif sıfır dışındaki sonlu sayılardan oluşuyorsa özgün dizi kullanılır. İç içe nesneler, `undefined`, `NaN`, sonsuzluk, negatif sıfır veya `BigInt` gibi değerler bulunduğunda **grubun tamamı** özgün JSON işleminden geçer. Bu sayede var olmayan alan, sıfır, `null` ve hata davranışları korunur. Uygun olmayan gruplarda ek denetim zaman alabilir.

Kural standart JavaScript yerleşik işlevlerini varsayar. Prototipleri veya yerleşik işlevleri dinamik olarak değiştiren uygulamalarda eşdeğerlik garanti edilmez. `--no-source` kaynak dönüşümlerini kapatır. Özgün dosya değiştirilmez.

## Deney

Linux x86-64 üzerinde Node.js v24.22.1 ve Bun 1.5.0 ayrı ayrı 0–3 numaralı mantıksal işlemcilerde çalıştırıldı. Ölçüm girdileri 250.000 ve 850.000 kayıttı. Ayrıca 0, 1, 2.047, 2.048 ve 2.049 kayıtla çıktı doğrulandı. Ayrı bir kontrolde iki ortamın özgün ve dönüştürülmüş çıktıları, 0 ile 16.385 arasında seçilen 14 kayıt sayısında aynıydı.

```bash
for runtime in node bun; do
  taskset -c 0-3 ./tavu optimize -o "yeni-$runtime" --runs 5 --confirm-runs 5 \
    --tree-ms 5 --cases example/aggregate-cases.json \
    --verify-cases example/aggregate-verify.json -- "$runtime" example/aggregate.cjs
  ./tavu verify "yeni-$runtime"
done
```

Makinenize uygun işlemci numaralarını kullanın. Ölçümler sırasında başka yerel işler çalışıyordu. PSS paylaşılan sayfaların süreç başına düşen kısmını içerir. Beş milisaniyede bir yapılan örnekleme kısa süreli tepeleri kaçırabilir. Sonuçlar bu iş yüküne özgüdür.


## İkinci ölçüm

Aşağıdaki değerler ilk elemeden sonra alınan beş yeni ölçümün medyanlarıdır. Özgün komut → ilk aşamada öne çıkan aday sırası kullanıldı.

| Ortam | Kayıt | Süre (ms) | CPU (ms) | Tepe PSS (MiB) | Tepe RSS (MiB) | Birlikte kazanç |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 250.000 | 437,4 → 183,4 | 241,4 → 121,2 | 19,6 → 17,4 | 60,7 → 57,6 | 5/5 |
| Node.js | 850.000 | 1223,5 → 444,2 | 685,0 → 187,7 | 27,5 → 17,6 | 68,5 → 58,0 | 5/5 |
| Bun | 250.000 | 192,4 → 165,0 | 127,1 → 103,9 | 37,8 → 31,5 | 40,2 → 34,2 | 3/5 |
| Bun | 850.000 | 706,0 → 326,2 | 343,3 → 227,5 | 44,2 → 33,3 | 46,6 → 36,1 | 5/5 |

[Node.js ölçümünde](../benchmarks/aggregate-node.json) yalnız kaynak değişikliği seçildi. 850.000 kayıtta süre %63,7, CPU süresi %72,6 ve tepe PSS %36,1 azaldı. İki girdide de beş eşleşmenin tamamında süre ve tepe PSS birlikte düştü.

[Bun ölçümünde](../benchmarks/aggregate-bun.json) kaynak değişikliği ve `--smol` ilk aşamayı birlikte geçti. İkinci aşamada 250.000 kayıt için beş eşleşmenin yalnızca üçünde süre ve tepe PSS birlikte azaldı. En az dört eşleşme gerektiğinden Tavu özgün Bun komutunu korudu.
