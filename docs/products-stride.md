# İstenen kategorinin satırlarını üretme

[Ürün sunucusu](../example/products.cjs) açılışta 256 nesne oluşturur. Kategorisi 3 olan ürünlerin sıra numaraları 3, 11, 19 şeklinde sekizer artar. İlk sorguda yeni aday bu 32 satırı doğrudan üretir. Toplamı ve JSON metnini özgün sırayla hesaplar. Sonraki sorgularda aynı metni kullanabilir. Ürün dizisini sürekli bellekte tutmaz.

Bu yöntem her istekte yeni nesneler üretmenin maliyetini her zaman karşılamaz. Özellikle 32.768 UTF-16 kod birimini aşan yanıtlar önbelleğe alınmaz. Sekiz kategorinin hepsi sorgulandığında her kategori için bir kez satır üretmek gerekebilir. Örnek kaynak dosyası 997 bayt, önceki önbellekli kopya 1.241 bayt ve yeni kopya 1.410 bayttır.

## Kapsam ve sınamalar

Tavu yalnız [sabit tablo kuralına](products.md) uyan ve grup sütununu doğrudan satır numarasının sabit bir sayıya bölümünden kalanla hesaplayan kodları seçer. Bölen 1 ile 64 arasında olmalıdır. Tekrarlanan grup sütunu, isim çakışması veya farklı bir ifade varsa önceki yöntem kullanılabilir. İstek anahtarı sayısal tamsayı olmalıdır. Örneğin `"0"`, `0n` ve `0.5` boş sonuç verir. `-0` ile `0` aynı gruptur.

[Çıktı testinde](../tests/test_static_json.py) 257 satır sekiz kategoriye bölündü. 0 ve 7 grupları tekrar istendiğinde toplam 65 satır üretildi. Tür dönüşümü yapıldığında hata fırlatan nesneler dahil geçersiz anahtarlar hiç satır üretmedi. Özgün ve dönüştürülmüş programın çıktıları Node.js ve Bun’da bayt düzeyinde aynıydı.

Tavu bu örnekte `source` adıyla istenen grubu üreten kopyayı, `source+full-table` adıyla tüm tabloyu tutan kopyayı ölçer. Çalıştırıcı ayarlarıyla birleştirme açıksa ikisini de Node.js’te `--optimize-for-size`, Bun’da `--smol` ile ayrıca dener. Analiz JSON’unda `strategy` alanının `stride` olması bu yöntemin uygulanabildiğini gösterir. Son kararı ölçümler belirler.

## Deney düzeni

İki ayrı Namespace 8×16 makinesinde [önceki deneyin](products-low.md) yük sırası, işlemci dağılımı ve süreleri kullanıldı. Her makinede 48 koşu yapıldı. Her koşu bir saniye ısınma ve beş saniye ölçüm içerdi. İlk deney özgün sunucuyu yeni kopya ve düşük bellek ayarıyla karşılaştırdı. İkinci deneyde iki kopya da aynı düşük bellek ayarıyla çalıştı. Eski önbellekli kopya önceki deneydekiyle birebir aynıydı.

Yüzdeler her deneyin kendi referansına göredir. İstek hızı ve istek başına sunucu CPU süresi toplamlar üzerinden hesaplandı. Tepe PSS ve p99 gecikmesi dört koşunun medyanlarıdır. Dört tekrar küçük farkların kalıcı olduğunu göstermek için yetersizdir.

## Özgün komutla karşılaştırma

[İlk makinede](../benchmarks/products-stride-namespace.json) 18.136.695 yanıt doğrulandı. Bu farklar satır üretiminin, JSON önbelleğinin ve çalıştırıcı ayarının birlikte etkisini içeriyor.

| Ortam | Eşzamanlı istek | İstek/sn | CPU/istek | Tepe PSS | p99 | Daha hızlı tur |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +%5,59 | −%9,77 | −%3,84 | −%6,64 | 4/4 |
| Bun | 1 | +%4,82 | −%8,35 | +%2,58 | −%6,42 | 4/4 |
| Node.js | 16 | +%53,26 | −%36,77 | −%2,46 | −%19,98 | 4/4 |
| Bun | 16 | +%15,31 | −%16,60 | −%4,62 | +%5,05 | 4/4 |
| Node.js | 64 | +%60,72 | −%38,46 | −%7,73 | −%17,94 | 4/4 |
| Bun | 64 | +%39,08 | −%29,95 | −%14,15 | −%10,29 | 4/4 |

64 eşzamanlı istekte her iki ortamda da hız arttı, CPU süresi, bellek ve p99 düştü. Tek eşzamanlı istekte Bun’ın tepe PSS değeri %2,58 arttı. 16 eşzamanlı istekte Bun’ın p99 gecikmesi %5,05 yükseldi. İlk amaç olan düşük yükteki Bun bellek artışını bu deneyde gideremedik.

## Önceki önbellekle karşılaştırma

[İkinci makinede](../benchmarks/products-stride-paired.json) 20.889.730 yanıt doğrulandı. Bu tabloda karşılaştırmanın iki tarafı da JSON sonuçlarını önbelleğe alıyor.

| Ortam | Eşzamanlı istek | İstek/sn | CPU/istek | Tepe PSS | p99 | Daha hızlı tur |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +%1,11 | −%1,00 | +%1,30 | −%3,07 | 3/4 |
| Bun | 1 | −%3,62 | +%4,81 | +%0,36 | +%5,16 | 1/4 |
| Node.js | 16 | −%1,20 | +%1,69 | −%2,54 | +%1,21 | 1/4 |
| Bun | 16 | +%1,94 | −%1,80 | +%0,62 | +%0,49 | 2/4 |
| Node.js | 64 | +%0,60 | −%0,40 | +%3,26 | −%0,73 | 3/4 |
| Bun | 64 | −%1,85 | +%1,83 | −%1,65 | +%3,17 | 2/4 |

Yeni yöntem daha az satır tutsa da süreç genelinde bellek ve hız için tutarlı bir üstünlük göstermedi. Özellikle tek eşzamanlı istekte Bun’ın hızı %3,62 düştü, CPU maliyeti %4,81 arttı. Yüksek trafikte özgün komuta göre görülen hız kazancının tamamını satır üretimine bağlayamayız.

## Otomatik seçim

[Üçüncü makinede](../benchmarks/products-stride-selection.json) her aday beş kez 16.000 istekle sınandı. Node.js’te düşük bellek ayarıyla yeni kopya %2,19, eski kopya %2,20 bellek kazancı gösterdi. İkisi de %3 eşiğinin altında kaldı.

Bun’da yeni kopya ve `--smol` ilk aşamada süreyi %16,98, CPU maliyetini %9,64 ve tepe PSS değerini %6,81 azalttı. Sürekli yük denemesinde tek eşzamanlı istekte bellek %9,97 arttı. 16 eşzamanlı istekte p95 yalnız iki eşleşmede koşulu sağladı. 64 eşzamanlı istekte bellek kazancı %0,25 oldu. Bu deneyde yalnız ilk sıradaki aday sürekli yüke alındı. Tavu iki ortamda da özgün komutu korudu.

## Yeniden çalıştırma

İlk iki komut arşivi çevrimdışı okur. Sonraki üç Namespace komutunun her biri ayrı ücretli makine açar.

```bash
./tavu latency-report benchmarks/products-stride-namespace.json
./tavu latency-report benchmarks/products-stride-paired.json --json
mkdir -p .work
scripts/namespace_gate.sh .work/yeni-ozgun low
scripts/namespace_gate.sh .work/yeni-karsilastirma stride
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/yeni-secim products
```
