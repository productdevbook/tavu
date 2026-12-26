# Node.js ve Bun ile HTTP API testi

[Ham sonuçlar](../benchmarks/api.json) her turun istek sayısını, hata sayısını, süresini ve sunucu belleğini içerir.

## Sonuçlar

32 koşuda 1.818.838 yanıt doğrulandı. Hata çıkmadı. Her satır dört koşuyu kapsar. Bellek değerleri MiB cinsindendir.

| Test | Ortam | Seçim | Başarılı istek | İstek/sn | RAM (PSS) | En yüksek RSS |
|---|---|---|---:|---:|---:|---:|
| Ürün | Node.js | Özgün | 312948 | 15640.1 | 28.91 | 74.63 |
| Ürün | Node.js + Tavu | combined | 310454 | 15519.3 | 28.19 | 73.05 |
| Ürün | Bun | Özgün | 443066 | 22150.0 | 67.38 | 71.07 |
| Ürün | Bun + Tavu | release | 442269 | 22111.6 | 66.98 | 70.37 |
| Dizi | Node.js | Özgün | 6690 | 331.1 | 87.44 | 131.65 |
| Dizi | Node.js + Tavu | source | 293096 | 14652.0 | 34.75 | 79.44 |
| Dizi | Bun | Özgün | 5121 | 252.8 | 70.93 | 73.36 |
| Dizi | Bun + Tavu | release | 5194 | 256.1 | 70.41 | 73.7 |

Ürün API’sinde Bun en yüksek hızı verdi. Node.js için seçilen bellek ayarları bağımsız testte belirgin bir hız kazancı sağlamadı. PSS %2,5 düştü. Bun’da her iki testte de aynı komut tekrar çalıştığı için farkları Tavu’ya bağlayamayız.

Yapay testte Node.js için Tavu, `records = [...records, i * 19 % 23]` satırını `records.push(i * 19 % 23)` ile değiştirdi. İstek hızı 44,3 katına çıktı ve PSS %60,3 düştü. Kazanç bu kopyalama örüntüsüne özgüdür.

## Testin kapsamı

- [Ürün API’si](../example/products.cjs) sekiz kategoriden birine ait 32 ürünü bellekteki 256 kayıt arasından seçer, fiyatları toplar ve JSON döndürür. Harici veritabanı, disk erişimi ve TLS yoktur. Elle denemek için `node example/products.cjs` veya `bun example/products.cjs` çalıştırıp `http://127.0.0.1:3000/products/0` adresini açın.
- [Yapay dizi testi](../example/server.cjs) her eleman eklendiğinde bütün diziyi kopyalar. İstemci 1.200 ile 1.270 arasında sekiz farklı boyut ister. Bu örnek Tavu’nun belirli bir kod dönüşümünü sınar.
- Her iki ortam da aynı CommonJS dosyalarını ve `node:http` arayüzünü kullanır. Bun’a özel `Bun.serve` ölçülmedi. Tavu 1.0.0 Node.js için kaynak kodunu ve V8 ayarlarını inceleyebilir. Bun’ı genel bir ELF programı olarak görür. BOLT iki ortamda da kapalıdır. `release` özgün komutu aynen çalıştırır.

## Ölçüm

Ubuntu 24.04 x86-64, Ryzen 5 3600, Node.js 24.22.1, Bun 1.5.0 ve Go 1.27.1 kullanıldı. Bilgisayarda başka işler de çalışıyordu. Küçük farklar tekrarlarda değişebilir.

1. [Ayar seçimi](../scripts/tune_api.sh) her API ve çalışma ortamı için ayrı yapılır. Tavu, ürünler için 16.000 ve dizi testi için 400 istekle beş tur ölçer. Ek kontrol aynı girdileri farklı sırada 37 istekle sınar. Seçim ve paket doğrulama süreleri performans tablosuna girmez.
2. [Bağımsız test](../scripts/bench_api.py) her koşuda tek bir sunucu başlatır. Sunucu ve istemci ayrı fiziksel çekirdek gruplarında çalışır. Dört tur boyunca her sürüm her sırada bir kez yer alır. Her koşuda bir saniyelik ısınmadan sonra beş saniye boyunca istek gönderilir. Başlamış istekler tamamlanır. Hız, toplam başarılı istek sayısının toplam gerçek ölçüm süresine bölümüdür.
3. [Go istemcisi](../scripts/api_load.go) yerel HTTP/1.1 üzerinden bağlantıları yeniden kullanır. Aynı anda en fazla 16 istek vardır. Yalnızca HTTP 200 ve beklenen gövdeyi bayt bayt doğrulayan yanıtlar başarılı sayılır.
4. RAM sütunu her koşuda yaklaşık 40 ms arayla örneklenen sunucu PSS değerinin tepe noktasını alır ve dört tepenin medyanını gösterir. PSS paylaşılan sayfaların süreç payını sayar. JSON ayrıca süreç ömrü boyunca Linux’un kaydettiği en yüksek RSS değerini içerir. İstemcinin belleği dahil değildir.

## Tekrar çalıştırma

Depo kökünde [Linux paketini derleyin](../README.md) veya hazır paketi `dist/tavu-linux` konumuna koyun. Go, Python 3, Node.js, Bun ve taskset gerekir. Yeni bir çıktı dizini kullanın.

```bash
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0,1,2,6,7,8 --client 3,4,5,9,10,11
cat "$out/results.json"
```

CPU numaralarını kendi makinenizde `lscpu -e=CPU,CORE` çıktısına göre ayarlayın. Aynı fiziksel çekirdeğin iş parçacıklarını aynı grupta tutun.
