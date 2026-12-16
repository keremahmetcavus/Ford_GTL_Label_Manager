# Proje geçmişi ve kararlar

1. **Web sürümü → Python** (25.11.2026): Tarayıcıda çalışan HTML/JS uygulama (jsPDF, JsBarcode, zxing-wasm, pdf.js) PySide6'ya birebir aktarıldı, sonra web sürümü silindi.
2. **2026 şartnamesine güncelleme**: 7 Ford dokümanı incelendi (GTL_KURALLARI.md kaynaklar). Eklenenler: bölge (D1 ASN / Line Feed, boyut), ILVS-MIXED-MASTER tipi, seri DI tablosu (uyuşmazlık hata), Ford QR şablonu (zorunlu DI'lar boş değerle), GPIRS / CASH (14D) / Line Feed (20L) / lisans plakası alanları, G1'de etiket tipi yazısı, DI'sız 1D seri barkodu, Mixed-Master yükleme listesi, sertifika paketi, denetleyicide sertifikasyon kontrolleri.
3. **Arayüz yeniden tasarımı**: Kullanıcının verdiği referans ekran ("Etiket Denetim Merkezi") tasarım diline göre: lacivert yan menü, KPI kartları, hap filtreler, kontrol listesi, adım çubuğu. Bu dil `control-center-ui` skill'i olarak kaydedildi (`~/.claude/skills/control-center-ui`).
4. **Exe**: PyInstaller tek dosya; `--selftest` modu eklendi; veri exe yanında.
5. **Tedarikçi rehberi**: `docs/build_supplier_guide.py` → Avrupa sevkiyatları için 12 sayfalık Türkçe ERP kurulum rehberi; örnek etiketler uygulamanın motoruyla çizilir ve denetleyiciden 0 hatayla geçer.
6. **Avrupa kap tabanı 8 karakter** (BAO 5.7.2): etiket ve denetleyicide bölgeye bağlı; anaveride 9.
7. **Hız** (27.11.2026): Başka dile aktarma (C#) yerine Python'da kalındı. Klasör paketi + tembel yükleme + sayfaların gecikmeli kurulumu ile açılış ~1 sn (MIMARI.md §6). Davranış farkı olmaması için eski/yeni sürüm denetim çıktısı ve ekran görüntüleriyle karşılaştırıldı.
8. **Taşınabilir paket** (01.12.2026): Tek dosya exe bırakıldı; Offline_Pdf_Editor'deki gibi `dist\Ford_GTL_Label_Manager\` klasörü + `_internal` + portable zip (`build.ps1`). Eski `dist\data` verisi yeni klasörün `data\`'sına taşındı.
9. **Ford GTL sertifikasyon geri bildirimi – Mixed-Master** (17.12.2026): Container/Master/Mixed onaylandı; Mixed-Master için düzeltme istendi. Yapılanlar: Mixed-Master (ve ILVS) parça no / açıklama / miktar taşımaz (QR'da P/Q değersiz, bloklar boş, doluysa satır hatası); F1 seri barkodu DI ile başlar (M945654147). MIXED (5S) kutu etiketinde parça no/miktar kullanıcının isteğiyle isteğe bağlı kaldı. Rehberde tip tanımları düzeltildi (önceden Mixed "yükün tamamı", Mixed-Master "parça başına özet" diye ters anlatılıyordu), Mixed örneği eklendi. Container/Master/Mixed etiket çıktısı piksel olarak değişmedi.

## Kullanıcı tercihleri

- İletişim Türkçe. Teknik terimler sade anlatılmalı.
- "Python sürümünden hiçbir fark olmasın": başka dile aktarımda davranış ve çıktı birebir aynı kalmalı.
- Hedef: her Windows bilgisayarda portable, yönetici yetkisi gerektirmeyen, hızlı açılan uygulama.
- Kullanıcının gerçek verisi `data/` altında; dokunulmaz.
