# Namespace üzerinde Tavu V2 doğrulaması

[Ham ölçümler](../benchmarks/api-namespace.json) üç ayrı deneyi içerir. Ana yük testinde 10.249.817 yanıt doğrulandı. İstemci hata kaydetmedi. Aşağıdaki tabloda her satır dört koşunun toplamını, gerçek süreye bölünmüş istek hızını, dört tepe PSS değerinin medyanını ve en yüksek RSS değerini gösterir.

| Yük | Ortam | Seçilen ayar | Başarılı istek | İstek/sn | PSS (MiB) | RSS (MiB) |
|---|---|---|---:|---:|---:|---:|
| Ürün | Node.js | Özgün | 1.111.811 | 55.585 | 70,99 | 73,43 |
| Ürün | Node.js + Tavu | Özgün | 1.127.966 | 56.394 | 72,09 | 74,63 |
| Ürün | Bun | Özgün | 2.530.710 | 126.531 | 65,72 | 66,85 |
| Ürün | Bun + Tavu | Özgün | 2.734.216 | 136.706 | 66,07 | 67,43 |
| Dizi | Node.js | Özgün | 17.065 | 850 | 195,21 | 197,43 |
| Dizi | Node.js + Tavu | Kaynak ve bellek ayarları | 1.117.731 | 55.881 | 82,18 | 84,53 |
| Dizi | Bun | Özgün | 15.687 | 781 | 71,72 | 73,04 |
| Dizi | Bun + Tavu | Kaynak ve `--smol` | 1.594.631 | 79.729 | 61,80 | 64,09 |

Ürün API’sinde Tavu iki ortamda da özgün komutu seçti. Aynı Bun komutunun iki ayrı grubunda hız %8 farklı çıktı. Bu fark, testin kendi değişkenliğini gösteriyor. Ürün API’sinde kanıtlanmış kazanç yok.

Dizi testinde her istek 1.200–1.270 eleman oluşturuyor. Her eklemede tüm diziyi kopyalamak yerine `push` kullanıldığında iş yükü ciddi ölçüde azalıyor. Node.js’te tur bazında hız oranı 61,8–72,5 kat, Bun’da 95,7–109,7 kat aralığındaydı. Bu yapay örneği genel API hızlanması olarak yorumlamayın.

## Sayım ve içerik kontrolü

[Ayrı denetim](../scripts/audit_api.py) geçici sunucu kopyalarına istek sayacı ekledi. Her sürüm iki saniye çalıştı. Sekiz koşuda istemcinin başarılı yanıt sayısı ve sunucunun aldığı istek sayısı tek tek eşleşti. Toplam 651.523 istek sayıldı. Bu koşular hız ölçümüne dahil edilmedi. Ayrıca Python istemcisi 88 istekte, sekiz ürün kategorisi ve ölçüm dışında tutulan dizi boyutları dahil, durum kodunu ve yanıt gövdesini kontrol etti. Geçersiz yollar ve sınır dışı değerler de sınandı. Bu kontroller tüm olası girdiler için eşdeğerlik garantisi vermez.

## Yalnızca kod dönüşümü

Önceki yerel seçimle aynı kodu ek çalışma ayarları olmadan 16 koşuda yeniden ölçtük. Dönüştürülmüş dosyalar yerel deneydekiyle bayt bayt aynıydı. 3.196.153 yanıt doğrulandı. Hata çıkmadı. Her sürüm bu kontrol grubunda yeniden ölçülen özgün sürümüyle karşılaştırıldı.

| Dizi testi | Başarılı istek | İstek/sn | PSS (MiB) | RSS (MiB) |
|---|---:|---:|---:|---:|
| Node.js | 16.993 | 846 | 195,98 | 197,84 |
| Node.js + kaynak | 1.131.994 | 56.597 | 83,88 | 85,64 |
| Bun | 18.040 | 899 | 71,65 | 73,20 |
| Bun + kaynak | 2.029.126 | 101.452 | 77,78 | 80,04 |

Kod dönüşümü tek başına Bun’ın hızını 112,9 katına çıkardı ve PSS’yi %8,6 artırdı. Ana deneyde dönüşüm ve `--smol` birlikte kullanıldığında hız 102,1 katına çıktı ve PSS %13,8 düştü. Yalnızca kod değiştirildiğinde Bun’da bellek tasarrufu görülmediği yönündeki yerel bulgu tekrarlandı. İki grup ayrı zamanlarda ölçüldüğü için aralarındaki farkın tamamını tek bir ayara bağlayamayız.

## Deney koşulları

Namespace üzerinde geçici 8 vCPU, 16 GB AMD EPYC makine ve Python 3.12.16 Bookworm konteyneri kullanıldı. Yerelde kullanılan Node.js 24.22.1, Bun 1.5.0, Tavu 2.0.0-dev ve test dosyalarının aktarımdan sonra SHA-256 değerleri doğrulandı. Go istemcisi yerelde derlendi. Sunucu 0–3, istemci 4–7 sanal işlemcilerinde çalıştı. Aynı çekirdeğin iş parçacıkları aynı gruptaydı. Trafik makine içinde HTTP/1.1 üzerinden geçti. Eşzamanlılık 16, ısınma bir saniye ve her ölçüm beş saniyeydi. Ayar seçimi ve ölçüm [yerel deneydeki](api-v2.md) sıra ile yeniden yapıldı. Makine ve çalışan diğer süreçler değiştiği için yerel PSS değerleriyle doğrudan karşılaştırma yapılmamalı.

Aynı CPU düzenine sahip bir Linux makinede hazır Linux paketi, Node.js, Bun, Go, Python ve taskset ile deney tekrarlanabilir.

```bash
out=$(mktemp -d)
scripts/tune_api.sh "$out"
python3 scripts/bench_api.py "$out" --server 0-3 --client 4-7
python3 scripts/audit_api.py "$out"
python3 scripts/bench_api.py "$out" --server 0-3 --client 4-7 --source-only
```

Son komut her iki ortamda da kaynak dönüşümü seçilmesini gerektirir. Ayrı `source.json` dosyasına yazar.
