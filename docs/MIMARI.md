# Mimari

## 1. Bağımlılıklar

| Python paketi | Kullanım | Başka bir dile aktarırken karşılık |
|---|---|---|
| PySide6 6.11 | arayüz | (C#) WPF / WinForms |
| reportlab | etiket ve rapor PDF'i, yazı genişliği ölçümü | PDFsharp / QuestPDF (yazı ölçümü aynı TTF ile yapılmalı) |
| qrcode | QR matrisi (Q, Byte, sürüm 14 / otomatik) | ZXing.Net veya QRCoder |
| zxing-cpp | QR + Code 128 çözme (rotation, ec_level, extra.Version, symbology_identifier) | ZXing.Net / zxing-cpp .NET |
| pymupdf | PDF → görüntü, karakter konumları (rawdict), önizleme | PDFium (PdfiumViewer / Docnet.Core) |
| numpy, Pillow | görüntü analizi, işaretleme | System.Drawing / SkiaSharp |
| openpyxl | Excel | ClosedXML |

Fontlar `fonts/`: `narrowBold.ttf` (Liberation Sans Narrow Bold – etiket kalın alanları), `sans.ttf` / `sansBold.ttf` (Liberation Sans – rapor ve tedarikçi rehberi). Etiket normal ve başlık yazıları Helvetica (reportlab'ın standart 14 fontu). İkonlar Windows'taki "Segoe MDL2 Assets".

## 2. Veri modeli – `data/gtl_data.json`

```json
{ "app": "Ford_GTL_Label_Manager",
  "master": { "SUP": {"<supplier>": {"supplier":"","supplier_name":""}},
              "CUS": {"<cust_code>": {"cust_code":"","customer":""}},
              "PRT": {"<part>": {"part","description","quantity","uom","container","gross_weight","weight_unit","dock_code","storage_loc","line_feed","sup_part"}} },
  "links": [["<supplier>","<cust_code>","<part>"], …],   // tedarikçi – müşteri – parça eşleştirmeleri
  "settings": { "region":"EU|SA|NA", "label_size":"auto|6x8|4x6|custom", "page_mode":"a4|label", "serial_bc_di":false,
                "label_w_mm":203.2, "label_h_mm":148.08, "box_h_mm":74.04, "offset_x_mm":0, "offset_y_mm":0,
                "xdim":0.015, "border":true, "slashed_zero":true, "half_mode":"cut|stock", "serial_digits":9 },
  "next_serial": 1,
  "jobs":   [ {"at":"ISO UTC","by":"","file":"x.pdf","count":n,"labels":[{"s":"S000000001","p":"","q":"","t":"","h":false}],"serials":[...]} ],
  "draft":  [ {<etiket satırı: FIELDS anahtarları + isteğe bağlı "_printed": basım zamanı>} ],
  "checks": [ {"at","files","total","ok","err"} ] }
```
Yazma atomik (geçici dosya + `os.replace`). Yedek dosyası (`backup_data`) aynı yapıda, `version: 1`. Jobs en fazla 1000, checks 200, draft 400 satır.

Etiket satırı alanları (`FIELDS`, sırayla): supplier, supplier_name, cust_code, customer, part, description, quantity, uom, container,
gross_weight, weight_unit, dock_code, storage_loc, line_feed, sup_part, delivery_doc, label_type, label_date, copies, half_size,
lot, exp_date, cash_date, shift, work_center, control_item, part_control, finis, gpirs, license_plate, serial_di, serial.
Her alanın başlık, blok, DI, maks uzunluk, tip (A/N, N, D, LIST, INT, BOOL), grup ve Excel başlık eşanlamlıları `core.FIELDS`'tadır.

## 3. Etiket çizimi

- `Painter` tasarım koordinatlarını (inç, sol üst orijin) gerçek etikete `pl()` parça parça doğrusal eşlemesiyle taşır.
  Tasarım ızgarası 4×6: X `[0, 1.40, 3.19, 6.0]`, Y `[0, 0.69, 2.29, 2.76, 3.16, 3.55, 4.0]`. 6×8 gerçek sınırları (Exhibit 1.2):
  X `[0, 1.87, 4.24, 8.0]`, Y `[0, 1.02, 3.44, 4.14, 4.74, 5.33, 5.83]`. Font ölçeği `fs = min(W/6, H/4)` (başlıklarda en fazla 1.25).
- Kutu etiketi (`draw_half`) doğrusal ölçeklenir (6×2 tasarım).
- `_text`: punto = min(üst punto, kutu yüksekliği × 72 / 0.718); sığmazsa yatay ölçek, sonra 0.5 pt adımlarla küçültme.
- PDF: A4'te normal etiketler 2'şer (aralık 0.3" sığarsa), kutu etiketleri 4'er dikey ortalı; `offset_x/y_mm` kaydırma. `page_mode=label`: her etiket kendi boyutunda sayfa. `half_mode=stock`: kutu etiketi tam boy stokun alt yarısına, üstte kesik çizgi ve "SUPPLIERS AREA".
- **Paritenin doğrulanması**: Aynı satır için iki sürümün PDF'i 300 dpi'da piksel karşılaştırması ve `qr_payload` metin eşitliği.

## 4. Denetim akışı (`run_check`)

1. `load_file`: PDF → her sayfa `opts.dpi` (300/400/600) ile RGB; kelimeler `rawdict` karakter konumlarından kurulur (PyMuPDF yakın satırları tek span yaptığı için). Görsel → Pillow, DPI dosyadan veya kullanıcıdan.
2. `prepare_page`: zxing ile çöz; QR döndürülmüşse 90° adımlarla düzelt.
3. `check_page`: her QR için etiket dikdörtgenini bul (sayfa boyutu standartsa tüm sayfa; değilse QR konumundan tahmin + `snap_rect` çerçeve yakalama), standardı seç (`choose_std`), kodları ve kelimeleri etikete göre kırp.
4. `check_label`: GTL_KURALLARI.md §6 kuralları. Bulgu: `{sev, field, ref, msg, expected, found, box, cat}`.
5. `_file_checks`, `check_batch` (dosyalar arası seri tekrarı, sıralama, numaralama), `annotate` (numaralı kırmızı/turuncu kutular).
6. `audit(r)` → `r["audit"]`: QR içerik tablosu (`rows`: di, name, value, state, expected, msg; QR'da olmayan zorunlu DI `value=None`), QR dışı kontrol grupları (`checks`) ve doğruluk
   (`passed/total/pct`). Doğruluk = hatasız kontrol / toplam kontrol; kontroller: QR yapısı + her QR elemanı + seri no, barkodlar, okunur yazılar (yalnız metinli PDF), ölçü, dosya.
   Uyarı geçmiş sayılır, hata varsa asla %100 olmaz, QR okunamazsa %0. Bulgu → DI eşlemesi `_finding_di` alan adından yapılır: yeni QR bulgusu `QR Ad (DI)` biçiminde adlandırılmalı.
7. `build_report` (reportlab platypus): özet + doğruluk, "Kontrolü geçmeyen QR içerikleri" tablosu, etiket başına işaretli görsel + QR içerik tablosu + bulgular.

## 5. Arayüz

`app.MainWindow`: yan menü (`NAV`) + üst çubuk (breadcrumb, geçmişte arama, avatar) + `QStackedWidget`.
- `LabelsPage`: bölge seçici, sade etiket listesi (satır düğmeleri Düzenle / Görüntüle / Kopyala / Sil; Supplier GSDB, Cust GSDB, Part No, Label Type, Label Count, Kutu Etiketi, Durum), PDF / yükleme listesi / sertifika paketi, adım çubuğu, taslak otomatik kaydı (2.5 sn).
  - `LabelForm`: ekleme/düzenleme formu; anaveriden otomatik doldurma, alan altında hata; eksik veriyle kaydedilebilir. `LabelView`: önizleme + 5 kategorili kontrol listesi.
  - `row_status`: Basıldı (`_printed`; içerik değişince veya kopyada silinir) / Eksik Veri / Hatalı Veri / Hazır. `print_scope`: seçili satırlar, seçim yoksa basılmamış tümü.
- `CheckPage`: dosya ekleme (sürükle-bırak, klasör), seçenekler, `QThread` içinde denetim, dosya başına tek satır (Dosya, Durum: doğruluk yüzdesi), rapor. Ayrıntılar yalnız PDF raporunda.
- `MasterPage`, `HistoryPage`, `SettingsPage`.
Diyaloglar `ui_common.dialog()` (HTML gövde + butonlar), bildirim `toast()`.

## 6. Derleme ve dağıtım

- `gtl_label_manager.spec` → taşınabilir klasör paketi `dist\Ford_GTL_Label_Manager\` (exe + `_internal\`, ~154 MB);
  `build.ps1` ayrıca `dist\Ford_GTL_Label_Manager_portable.zip` (~70 MB, verisiz) üretir. Düzen Offline_Pdf_Editor (PDFStudio) ile aynı.
- `build.ps1`, PyInstaller çıktı klasörünü sildiği için `dist\Ford_GTL_Label_Manager\data` klasörünü derlemeden önce
  %TEMP%'e taşır ve sonra geri koyar. `build_exe.bat` paketleri kurup `build.ps1`'i çağırır.
- `console=False`, `fonts/` ve `assets/` gömülü; kullanılmayan Qt modülleri `excludes` ile, kullanılmayan Qt DLL/eklenti/çevirileri
  `DROP` ile paket dışı (çalışma anında yüklenen Qt dosyaları: Qt6Core/Gui/Widgets, qwindows, qmodernwindowsstyle, qico – hiçbiri DROP'ta değil).
- **NumPy 2.x**: PyInstaller 6.5 kancası `numpy._core` alt modüllerini toplamıyor; spec'te `collect_submodules("numpy._core")`
  ve `numpy.linalg` var. Eksik olursa exe açılır ama denetim "Dosya açılamadı … numpy C-extensions" verir → `--selftest` FAIL.
- Yönetici yetkisi gerekmez; veri exe'nin yanındaki `data/` klasöründe (yazılabilir bir klasöre konmalı).

### Açılış hızı (27.11.2026 ölçümü, pencere görünene kadar)

| Paket | Önce | Hızlandırma sonrası |
|---|---|---|
| Tek dosya (artık üretilmiyor) | 3,6–4,9 sn | 2,5–2,8 sn |
| Klasör | 1,7–2,3 sn | **0,8–1,3 sn** (01.12.2026, zip'ten açılan temiz klasörde 0,8 sn) |

Yapılanlar (davranış ve görünüm değişmedi; denetim sonuçları ve tüm sayfaların ekran görüntüleri eski sürümle bayt/piksel aynı):
- **Tembel yükleme**: `gtl/lazy.py` `LazyModule`; `checker.py`'de `np`, `Image`, `ImageDraw`, `ImageFont` ilk kullanımda yüklenir. `excel.py`'de openpyxl fonksiyon içinde import edilir. Bu modüller spec'lerde `hiddenimports`'ta (PyInstaller statik olarak göremez). Yeni ağır bağımlılık eklenirse aynı yol izlenmeli.
- **Sayfaların gecikmeli kurulumu**: `MainWindow` açılışta yalnız "Etiket Oluştur" sayfasını kurar; diğerleri `build_rest()` ile pencere göründükten hemen sonra birer birer (ya da ilk açıldıklarında `page(key)` ile) kurulur. Sayfalara `self.page(key)` ile erişilir; `self.pages` yalnız kurulmuş sayfaları içerir.
- Denendi ve **reddedildi**: stil sayfasını pencere kurulduktan sonra uygulamak (~0,3 sn kazanç) Etiket Denetimi tablosunun sütun genişliklerini değiştiriyordu.
- Kalan süre: Qt/PySide6 yüklemesi (~0,3 sn), reportlab (~0,13 sn, `setup_fonts` ve önizleme için gerekli), ilk sayfanın kurulumu.
