# Ekosistem paketleri

[Sonuçlar](../../docs/ekosistem.md) ve [ön kayıt](../../docs/ekosistem-plan.md) aynı proje sırasını gerektirmez. Proje kimliği ve sürüm için [projects.txt](projects.txt) kullanılır. Her satır depo, tam Git kimliği ve lisansı verir. Parso’da MIT yanında PSF kapsamındaki dosyalar için de kaynak arşivindeki LICENSE geçerlidir.

## Güvenilmeyen kodu çalıştırma

Yalnız Namespace üzerinde, kimlik bilgisi ve ana makine bağlantısı olmayan yeni bir kapsayıcı kullanın. Her proje için boş bir /bench dizinine Tavu’dan yalnız native/runner.c, tavu_core içindeki Python dosyaları, scripts/ecosystem ve ilgili findings dizinini aynı yollarla kopyalayın. Git geçmişi veya kişisel ayar göndermeyin. Deneyde kullanılan Docker kalıpları aşağıdadır.

- Python için `python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3`
- JavaScript için `node:22-bookworm@sha256:9e8b1147e80ab337b0f2f41bfac690fea276ca07260da6131096cee403152d63`

Kapsayıcıda /bench içinden örneğin `bash scripts/ecosystem/reproduce.sh tinydb` çalıştırın. Betik kaynak arşivini indirir, projeyi kurar, profil ve dört ölçeği kaydeder, testleri çalıştırır. Yama varsa ikinci kopyada uygular, testleri tekrarlar ve eşleştirilmiş ölçümleri JSON olarak yazar. Test ayrıntıları before.log ve after.log içindedir. Doğrudan ve geçişli bağımlılıkların tüm sürümleri kilitli olmadığı için sonuç değişebilir. Reddedilen adayların kodu saklanmaz. Aynı denemeyi kurmak isteyenler cause alanındaki değişikliği ayrı kopyaya uygulayabilir.

## finding.json şeması

Her proje dizininde README.md ve bir JSON nesnesi gerekir. Yalnız confirmed durumunda fix.patch bulunur. Zorunlu alanlar aşağıdadır.

| Alan | Tür ve anlam |
|---|---|
| project, commit | Depo adı ve 40 basamaklı Git kimliği, ikisi de metin |
| file, function | Kaynak yolu ve profildeki işlev adı. Üretilen JS için yol şablona aittir |
| cause, limits, reproduce | Neden ve denenen değişiklik, yorum sınırları ve kapsayıcı komutu, boş olmayan metin |
| status | confirmed doğrulandı, rejected denendi ve elendi, unfixed neden bulundu ama denenmedi, none neden bulunamadı |
| evidence.hotspots | 1–3 nesne. file, function, line ile Python için calls ve self_ms, V8 için samples ve sample_percent |
| evidence.scale | Özgün sürümün 1×, 2×, 4×, 8× sıralı dört ölçümü |
| evidence.repetition, evidence.upstream | Tekrar sayımı ve önceki çalışma aramasının metin özeti |
| evidence.checks | Eşitliği denetlenen iki ayrı girdinin ortak stdout SHA-256 değerleri, ön kayıt sırasıyla |
| before, after | Aynı dizindeki elemanları bir çift olan yedişer ölçüm. İlk çift özgün sürümle başlar |
| tests | before ve after metinleriyle tam test sonucu |

Her ölçümde seconds ve cpu_seconds saniye, peak_kib KiB cinsinden pozitif sayıdır. stdout ve stderr onaltılık SHA-256 metinleridir. Yamasız ve denenmemiş durumlarda before, after ve checks boş dizidir, tests.after null olur. İsteğe bağlı evidence.failures başarısız test kimliklerini, discarded elenen ilk denemeyi ve gerekçesini, replay bağımsız tekrarı tutar. Son ikisi before, after ve checks içerir. Karara katılmazlar.

`python3 scripts/check_findings.py` dış kod çalıştırmadan paketleri ve kararları denetler. Dosyaların kaynağını doğrulamaz.
