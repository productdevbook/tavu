# Ürün API’sinde düşük bellek ayarı ve sabit JSON önbelleği

[Önceki yerel deneyde](bosta-bellek.md) Node.js’te istek işleme hızı artarken bekleme sonundaki bellek azaldı. Bu kez aynı [ürün API’si](../example/products.cjs) için iki ayrı Namespace 8×16 makinesinde Node.js v24.22.1 ve Bun 1.5.0 kullandık. Tavu’nun dönüştürdüğü kopyaya Node.js’te `--optimize-for-size`, Bun’da `--smol` ekledik. Özgün komutların ayarları değişmedi.

## Otomatik seçim

[Tavu 2.0.0-dev.20 ölçümleri](../benchmarks/products-low-selection.json) her aday için beş tekrarda 16.000’er istek ve farklı girdilerle yanıt kontrolleri içeriyor. İki ortamda da Tavu özgün komutu korudu.

- Node.js’te birleşik aday medyan süreyi %24,10 ve CPU süresini %21,09 azalttı. Tepe PSS 73.231 KiB’den 71.037 KiB’ye düştü. Kazanç %2,996 oldu. Beş eşleşmenin dördünde hem süre hem bellek düştü. Karar yuvarlanmamış değerlerle verildiği için %3 bellek koşulu sağlanmadı.
- Bun’da ilk aşamada süre %9,09, CPU süresi %4,71 ve PSS %5,93 azaldı. Ancak üçer saniyelik sürekli yükte tek eşzamanlı istekte bellek %6,21 arttı. 16 eşzamanlı istekte p95 gecikmesi %2,81 arttı. 64 eşzamanlı istekte bellek yalnız %1,47 azaldı.

Deney sırasında yerel başlatma betiğini değiştirdiğim için raporları indirdikten sonra kabuk dosyanın sonunu tekrar okuyup hata verdi. Uzak makinede iki paket de doğrulamadan geçti. İndirilen arşivden iki JSON kaydı okundu ve seçimler ham veriden yeniden doğrulandı.

## Üç yük düzeyinde doğrudan karşılaştırma

[Ham ölçümlerde](../benchmarks/products-low-namespace.json) her yük düzeyinde her komut dört kez çalıştı. Her koşu yeni bir sunucu, bir saniye ısınma ve beş saniye ölçüm içerdi. Komut sırası turlar arasında değişti. Sunucu 0–3, istemci 4–7 numaralı mantıksal işlemcilerde çalıştı. Özgün betiğin ve dönüştürülmüş kopyanın yanıtları beklenen HTTP durumuna ve gövdeye göre doğrulandı.

Hız toplam başarılı istek sayısının toplam süreye bölümüdür. CPU maliyeti sunucu sürecinin kullanıcı ve çekirdek CPU sürelerindeki toplam artışın doğrulanmış istek sayısına bölümüdür. İstemci CPU süresi dahil değildir. Tepe PSS yaklaşık 40 ms aralıkla örneklendi. Bellek ve p99 sütunları dört koşunun medyanlarını karşılaştırır.

48 koşuda 15.625.994 yanıt doğrulandı. Tablodaki yüzdeler aynı ortamdaki özgün komuta göre değişimi gösterir. Son sütun, dört turun kaçında adayın daha çok istek işlediğini gösterir.

| Ortam | Eşzamanlı istek | İstek/sn | CPU/istek | Tepe PSS | p99 | Daha hızlı tur |
|---|---:|---:|---:|---:|---:|---:|
| Node.js | 1 | +%4,89 | −%7,65 | −%4,19 | −%4,63 | 4/4 |
| Bun | 1 | +%4,70 | −%7,87 | +%1,98 | −%6,12 | 4/4 |
| Node.js | 16 | +%53,26 | −%36,95 | −%1,03 | −%16,73 | 4/4 |
| Bun | 16 | +%8,91 | −%10,28 | −%5,88 | −%1,69 | 3/4 |
| Node.js | 64 | +%58,65 | −%37,85 | −%4,56 | −%15,50 | 4/4 |
| Bun | 64 | +%19,84 | −%17,63 | −%6,38 | −%2,16 | 3/4 |

Node.js’in hız ve CPU kazancı yüksek yükte büyüdü. 16 eşzamanlı istekte bellek kazancı %3’ün altında kaldı. Bun’da düşük yükteki bellek artışı iki deneyde de görüldü. İki makinedeki yük süreleri ve ölçüm yöntemleri farklı olduğu için sonuçları ayrı değerlendirdik. Aynı kategorileri tekrar isteyen bu API’den elde edilen sonuçlar değişken içerikli hizmetlere genellenemez.

## Tekrarlama

İlk komut arşivi çevrimdışı okur. Sonraki iki deney ayrı ücretli Namespace makineleri açar. Seçim deneyi yerel Linux paketini kullanır. Kaydedilen seçim raporu için dev.20 kullanıldı.

```bash
./tavu latency-report benchmarks/products-low-namespace.json
mkdir -p .work
scripts/namespace_gate.sh .work/yeni-low low
uv run --with pyinstaller==6.22.3 python scripts/native.py --bundle
scripts/namespace_gate.sh .work/yeni-secim products
```
