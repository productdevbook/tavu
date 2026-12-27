# Ekosistem deneyi ön kaydı

[Seçki ve sürümler](../scripts/ecosystem/projects.txt) sabit. Hazır test takımı olan, yaygın kullanılan sekiz Python ve iki JavaScript kitaplığı seçildi. Kurulamayan da paydada kalır.

[Python girdileri](../scripts/ecosystem/load.py) sırasıyla 20 bin HTML satırı, 4 bin oturum verisi, 40 bin ürünün HTML listesi, 20 bin nesneyi sözlüğe dönüşüm, 40 bin üründe filtre ve izdüşüm, 6 bin üründe 25 arama, 3 bin HTTP isteği ve 1500 satır Python kodudur. [Node girdileri](../scripts/ecosystem/load.cjs) yüz ürünlük sayfayı 8 bin kez karşılaştırır veya 3 bin kez JSON'a dönüştürür.

Başlangıç 0, ölçek 1, 2, 4 ve 8. Sabit başlangıç gideri dışında doğrusal büyüme beklenir. Profil ve kabul yükü 4×. Ayrı çıktı kontrolleri (ölçek, başlangıç) olarak (1, 37) ve (2, 101). Yedi çift, önce özgün sürüm, sonra her tur ters sıra. Süre veya tepe RSS medyanında en az %3 düşüş, diğerinde en çok %5 artış, kazanan ölçütte en az beş çiftte düşüş gerekir. Her koşuda çıktı ve hata özetleri eşleşmeli, projenin tüm testlerinin sonucu korunmalı.
