# Tavu 2.0 geliştirme sürümünde Node.js ve Bun

Dizi kopyalama örneğinde Tavu, Node.js ve Bun için aynı JavaScript değişikliğini seçti. Node.js’te saniyedeki başarılı istek sayısı 44,8 katına çıktı ve tepe PSS medyanı %59 düştü. Bun’da hız 65,3 katına çıktı. **Bun’da sürekli yük altında bellek tasarrufu görülmedi.** Tepe PSS medyanı %0,6 ve en yüksek RSS %7 arttı.

Ürün API’sinde iki çalışma ortamı da özgün komutu korudu. Bu satırlardaki farklar aynı komutun farklı zamanlarda çalıştırılmasından kaynaklanıyor. Dizi testinin kazançları özellikle her adımda bir dizinin tamamını kopyalayan koda özgüdür.

## Bağımsız yük testi

[Ham veriler](../benchmarks/api-v2.json) 32 koşu ve 2.186.960 doğru yanıt içerir. HTTP veya gövde doğrulama hatası çıkmadı. Her satır dört ayrı beş saniyelik koşuyu kapsar. İstek hızı, gönderilmiş son isteklerin tamamlanma süresini de içerir. Bellek değerleri sunucuya aittir.

| Test | Ortam | Seçim | Başarılı istek | İstek/sn | Tepe PSS medyanı (MiB) | En yüksek RSS (MiB) |
|---|---|---|---:|---:|---:|---:|
| Ürün | Node.js | Özgün | 298458 | 14919.2 | 29.87 | 74.61 |
| Ürün | Node.js + Tavu | release | 305040 | 15246.9 | 31.56 | 75.63 |
| Ürün | Bun | Özgün | 395685 | 19781.7 | 66.63 | 69.47 |
| Ürün | Bun + Tavu | release | 392593 | 19622.7 | 66.12 | 70.63 |
| Dizi | Node.js | Özgün | 8224 | 407.9 | 87.51 | 132.37 |
| Dizi | Node.js + Tavu | source | 365850 | 18288.8 | 35.84 | 79.72 |
| Dizi | Bun | Özgün | 6403 | 317.4 | 70.64 | 73.47 |
| Dizi | Bun + Tavu | source | 414707 | 20730.5 | 71.04 | 78.62 |

## Ayar seçimi ve sürekli yük

Bun’ın dizi testinde sabit 400 istekle yapılan seçim sırasında PSS 61,2 MiB’den 43,5 MiB’ye indi. Beş saniyelik yükte dönüştürülmüş sürüm çok daha fazla istek işledi ve bu tasarruf tekrarlanmadı. Tavu seçim için sabit iş miktarını kullanıyor. Sabit zamanlı yük testi ayrıca çalıştırılıyor ve otomatik seçimi değiştirmiyor.

Her iki ortamda da [örnek sunucunun](../example/server.cjs) döngüsündeki `records = [...records, i * 19 % 23]` satırı `records.push(i * 19 % 23)` oldu. V1’de Bun genel bir ELF programı olarak inceleniyordu. V2, Bun ile JavaScript kopyasını ve `--smol` seçeneğini ayrı ayrı ve birlikte denedi. Dizi testinde yalnız kaynak dönüşümü seçildi. Ürün API’sinde `--smol` beş turun üçünde süreyi ve PSS’yi birlikte düşürdü. Kabul için dört tur gerekliydi.

## Tekrarlama

[V1’in ölçüm düzeni](api.md) korundu. Aynı makinede Node.js 24.22.1, Bun 1.5.0, Go 1.27.1 ve Tavu 2.0.0-dev kullanıldı. Bilgisayarda başka işler çalışıyordu. V1 ve V2 tablolarını farklı zamanlarda ölçtük. Etkiyi değerlendirirken aynı tablodaki özgün sürümü kullanın.

```bash
export TAVU=./tavu
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0,1,2,6,7,8 --client 3,4,5,9,10,11
```

CPU numaralarını makinenizin fiziksel çekirdeklerine göre ayarlayın. İki ortam da aynı `node:http` API’sini kullanır. Bun’a özel `Bun.serve` bu ölçüme dahil değildir.
