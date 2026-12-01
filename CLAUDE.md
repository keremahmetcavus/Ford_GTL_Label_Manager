# Ford GTL Label Manager

Ford **BAO-1122-L (1 Temmuz 2026)** Global Transport Label (GTL) etiketlerini oluşturan ve tedarikçi etiketlerini
denetleyen Windows masaüstü uygulaması. Python 3.12 + PySide6. Arayüz Türkçe, etiket içeriği İngilizce.
Kullanıcı Türkçe konuşur; yanıtlar Türkçe olmalı.

Ayrıntılar:
- **[docs/GTL_KURALLARI.md](docs/GTL_KURALLARI.md)**: uygulanan tüm şartname ve sertifikasyon kuralları. Kural değişikliğinde önce bu dosyaya bak.
- **[docs/MIMARI.md](docs/MIMARI.md)**: modüller, veri modeli, etiket çizim koordinatları, denetim akışı, derleme ve dağıtım.
- **[docs/GECMIS.md](docs/GECMIS.md)**: proje geçmişi ve verilmiş kararlar (neden böyle yapıldı).

## Komutlar

```powershell
python main.py                                  # uygulamayı çalıştır
python main.py --selftest                       # etiket üret → PDF → denetle; sonuç selftest.txt ("OK ..." beklenir)
.\build.ps1                                     # taşınabilir paket: dist\Ford_GTL_Label_Manager\ + dist\Ford_GTL_Label_Manager_portable.zip
python docs\build_supplier_guide.py             # docs\Ford_GTL_ERP_Kurulum_Rehberi_Avrupa.pdf (tedarikçi rehberi)
```

Test altyapısı yok; doğrulama `--selftest` ve yapılan değişikliğe göre hedefli betiklerle yapılır. Arayüz
ekran görüntüsü: `QT_QPA_PLATFORM=offscreen` font çizmez, gerçek platformda `window.grab()` kullan.

## Yapı (kısa)

| Dosya | Görev |
|---|---|
| `gtl/core.py` | Alan tanımları (FIELDS), `validate_row`, QR verisi (`qr_elements`/`qr_payload`), etiket çizimi (Painter, draw_full/draw_half), PDF (A4 / etiket sayfası), yükleme listesi, sertifika dosya adı |
| `gtl/code128.py` | Code 128 kodlayıcı (B/C kod setleri) |
| `gtl/checker.py` | Tedarikçi etiketi denetimi: zxing-cpp ile çözme, PyMuPDF ile PDF okuma, kurallar, işaretleme, PDF rapor |
| `gtl/store.py` | `data/gtl_data.json` (anaveri, ayarlar, seri sayacı, geçmiş, taslak, denetim özetleri) |
| `gtl/lazy.py` | `LazyModule`: ağır kütüphaneleri ilk kullanımda yükler (açılış hızı) |
| `gtl/excel.py` | Excel şablonu ve anaveri içe/dışa aktarma (openpyxl) |
| `gtl/ui_*.py`, `gtl/app.py` | PySide6 arayüzü: yan menü + 6 sayfa (Genel Bakış, Etiket Oluştur, Etiket Denetimi, Ana Veri, Basım Geçmişi, Ayarlar) |
| `gtl/ui_theme.py` | Tasarım dili (Control Center UI). Aynısı `~/.claude/skills/control-center-ui` skill'inde |
| `docs/build_supplier_guide.py` | Tedarikçi ERP kurulum rehberi PDF üreticisi (Avrupa) |

## Kurallar ve tuzaklar

- **`data/` kullanıcının gerçek verisidir**: silme, üzerine yazma. Testlerde `Store(path)` ile geçici bir dosya kullan.
- Etiket mantığını tek yerde tut: core.py'deki kurallar, denetleyici (checker.py), tedarikçi rehberi ve
  docs/GTL_KURALLARI.md birbiriyle aynı olmalı. Bir kural değişince dördünü birlikte güncelle.
- Bölge (`settings.region`: EU / SA / NA), D1 bloğunu (ASN veya Line Feed), varsayılan etiket boyutunu ve
  Avrupa'daki kap tabanı sınırını (8) belirler. `validate_row(raw, region)` her zaman bölgeyle çağrılır.
- Ana veri bölgeden bağımsızdır, `normalize_master` en geniş sınırla ("NA") doğrular.
- Qt stil sayfası tuzakları: global `font-family`, `setFont`'u ezer (ikon fontunu stil sayfasıyla ver); seçicisiz
  `setStyleSheet` tüm çocuklara uygulanır (`#objectName{}` kullan); Windows koyu modu `apply`/`main()` içinde açık temaya zorlanır.
- Exe olarak çalışırken veri `sys.executable` yanındaki `data/`'ya yazılır (store.py `APP_DIR`). `dist\Ford_GTL_Label_Manager\data` gerçek veri olabilir: derlemeyi `build.ps1` ile yap (korur), PyInstaller'ı doğrudan o klasöre çalıştırma.
- NumPy 2.x için spec'teki `collect_submodules("numpy._core")` gerekli; derleme sonrası `--selftest` mutlaka OK vermeli.
- Açılış hızı: ağır kütüphaneleri modül başında import etme (`gtl/lazy.py` veya fonksiyon içi import; spec `hiddenimports`'a ekle). Sayfalara `MainWindow.page(key)` ile eriş (sayfalar gecikmeli kurulur).
- Testlerde gerçek veriye dokunmamak için `Store(path)` ver; `store.APP_DIR` yamalamak yetmez (`DATA_FILE` import anında hesaplanır).
- `__pycache__/`, `build/` derleme çıktısıdır; commit etme.
- Commit/push yalnızca kullanıcı isterse.
