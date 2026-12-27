# Uygulanan GTL kuralları

Kaynaklar (kullanıcının Downloads klasöründe; proje içinde değil):
- **BAO-1122-L** Shipping Parts / Identification Label Standard (Global), 1 Temmuz 2026 (40 sayfa): ana şartname
- **GTL Technical Checks** (sertifikasyon ekibi e-postası): QR şablonu, seri DI, 1D seri barkodu, gönderim kuralları
- **GTL Technical Requirements & FAQ** (17.09.2026), **Label Quick Reference Guide** (04.08.2026), **QR Code Requirements**, **New Label Standard Process**, **FAQs** (30.09.2026)

Dokümanlar çeliştiğinde **sertifikasyon ekibinin dokümanı (Technical Checks)** esas alındı. Bu kararlar aşağıda **[KARAR]** ile işaretli.

## 1. Bölge, boyut, D1 bloğu

| Bölge (`region`) | D1 bloğu | QR'da | Varsayılan boyut |
|---|---|---|---|
| EU – Avrupa | DELIVERY DOC/ASN NUMBER (N) + Code 128 `N<ASN>` | N zorunlu (boşsa uyarı); 20L varsa eklenir | 6×8" / A5: 203.2 × 148.08 mm, kutu 74.04 mm |
| SA – Güney Amerika | ASN, Avrupa ile aynı | aynı | 4×6": 152.4 × 101.6 mm, kutu 50.8 mm |
| NA – K.Amerika / Asya-Pasifik / Afrika | LINE FEED LOC 2 (20L), barkodsuz | 20L zorunlu DI; N varsa eklenir | 4×6" |

- ASN en fazla 8, Line Feed en fazla 10 karakter. Kutu etiketinde ASN barkodu basılmaz (Exhibit 4.9).
- Bölgeler arası sevkiyatta iki boyut da kabul edilir. `label_size`: auto (bölgeye göre) / 6x8 / 4x6 / custom.

## 2. Etiket tipleri ve seri DI

| Tip | Seri DI (ilk = varsayılan) | G1'de yazı | Lisans plakası DI |
|---|---|---|---|
| CONTAINER | S, 3S | – | 1J |
| MASTER | M, 4S | MASTER | 6J |
| MIXED | 5S | MIXED | 5J |
| MIXED-MASTER | M, 4S | MIXED / MASTER (2 satır) | 5J |
| ILVS-MIXED-MASTER | G (yalnız NA; başka bölgede uyarı) | MIXED / MASTER | 5J |

- Tip ↔ DI uyuşmazlığı **hata**. QR'da tam olarak **bir** seri DI.
- **Mixed-Master (MIXED-MASTER, ILVS-MIXED-MASTER) karışık yükün tamamıdır: parça no, açıklama, miktar TAŞIMAZ** – doluysa satırda hata; etikette PART (P) ve QTY (Q) blokları boş, QR'da `P` ve `Q` değersiz (`P<GS>Q<GS>V…`). Kaynak: Ford GTL sertifikasyon geri bildirimi (2026-10-07; kullanıcının Mixed-Master örneği P=S1TB S11779 AA, Q=130 ile reddedildi).
- **MIXED (5S)** karışık yükteki tek kutudur: parça no, açıklama ve miktar **isteğe bağlı** (`OPTIONAL_PART_TYPES`); boşsa uyarı, QR'da P/Q boş değerle kalır. Geri bildirim parça ve miktarın Mixed kutu etiketlerinde yer aldığını söylüyor; **[KARAR]** kullanıcı zorunlu yapılmasını istemedi (17.12.2026), eskisi gibi kaldı.
- **[KARAR]** Geri bildirim P/Q için "blank/absent" kabul ediyor; şablon kuralıyla (Technical Checks 1) uyumlu kalmak için DI'lar değersiz yazılır. Denetleyici Mixed-Master'da P/Q'nun hiç olmamasını da kabul eder, değer taşımasını hata sayar.
- **[KARAR]** Mixed-Master için M/4S kullanılır (Quick Ref Guide görsellerinde 4S/5S geçiyor, Technical Checks M/4S diyor).
- Seri no: en fazla 9 karakter, A-Z0-9; 365 gün içinde aynı müşteriye tekrar edilmez (basım geçmişinden kontrol). Copies > 1 ise seri no boş olmalı (otomatik verilir).

## 3. QR verisi (ISO/IEC 15434 Format 06)

`[)>` RS `06` GS kayıt GS kayıt … RS EOT. RS=0x1E, GS=0x1D, EOT=0x04. Q hata düzeltme, Byte modu, 2.586 × 2.549", modül ≈ 0.035" (tam etikette sürüm 14 = 2.555"; 4×6 ve 6×8'de aynı gerçek ölçü, etiketle büyütülmez; BAO 3.1 ölçüleri 4×6 için en az sayar ve büyütmeye izin verir, bu yüzden denetleyici büyük QR'ı uyarmaz).

Kayıt sırası (`qr_elements`), **[KARAR]** Technical Checks örneğine göre:
1. Her zaman, boşsa da DI ile: `P Q V D 8V B Z L 1L`
2. EU/SA: `N` (her zaman) + `20L` (değer varsa) • NA: `20L` (her zaman) + `N` (değer varsa)
3. Seri: `<DI><seri>`
4. Değer varsa: `1P` (tedarikçi parça), `1T` (lot), `14D` (CASH), `15D` (son kullanma), lisans plakası (`1J/5J/6J`)

Biçimler: P = parça bölümleri **boşlukla** (`AB12 34567 CD`), B = kap taban/sonek boşlukla, D/14D/15D = YYMMDD, Q ve Z baştaki sıfırsız tam sayı.

## 4. Alan doğrulama (`validate_row`)

- Tüm metinler: yalnız ASCII 32–126 (Türkçe karakter yasak), büyük harfe çevrilir, `% / $ +` yasak.
- UoM yalnız şu listeden seçilir (kullanıcı kararı): EA, PC, KG, GM, LT, ML, MT, MM, BX, PK, PL; boş bırakılabilir, barkodlanmaz.
- Supplier GSDB ve Cust GSDB: tam 5 A-Z0-9. Customer: `FORD` ile başlar, en fazla 30. Supplier name en fazla 35, açıklama 36.
- Part: `[\s-]+` ile bölünür, etikette tire, QR'da boşluk; en fazla 30.
- Container: en fazla 2 bölüm; taban en fazla **9, Avrupa'da 8**; sonek en fazla 5.
- Quantity: yalnız rakam, sıfır olamaz, en fazla 6. Gross weight: ondalık kabul edilir, `floor(x+0.5)` ile yuvarlanır (uyarı), 1'in altı 1.
- Tarih girişleri: `25DEC2025`, `2025-12-25`, `25.12.2025`, `20251225`, `25.12.25`, Excel seri sayısı. Etikette `DDMMMYYYY`.
- Part control 2 veya 3 karakter, shift 1 karakter, weight unit KG/LB (KGS/LBS dönüştürülür), license plate A-Z0-9 ve en fazla 22.
- Exp ve CASH birlikte varsa F2'de Exp basılır, CASH yalnız QR'a yazılır (uyarı).

## 5. Etiket düzeni

- Blok koordinatları 4×6 tasarım biriminde (inç) çizilir, 6×8'e Exhibit 1.2 sınırlarıyla parça parça doğrusal eşlenir (MIMARI.md §3).
- Parça no 3 satır: önek sola, gövde ortaya, sonek sağa. Kontrol parçasında ters üçgen ▽ (barkoda girmez).
- **[KARAR]** 1D seri barkodu = DI'sız seri no (Technical Checks 5); **Mixed-Master'da `M`/`4S`, ILVS'de `G` barkodun başında** (BAO §4.2 + Ford GTL geri bildirimi: "Prefix the F1 serial with the MIXED_MASTER serial DI"); DI okunur satıra basılmaz. Diğer tipler Ayarlar'daki "Seri no barkoduna DI ekle" ile değiştirilebilir. Container/Master/Mixed DI'sız haliyle sertifikasyondan geri bildirim almadı.
- Code 128: X 0.010–0.017" (varsayılan 0.015", sığmazsa 0.010'a kadar küçülür), iki yanda ≥ 0.25" boşluk, seri barkodu ≥ 0.35" yüksek.
- Yazı boyutu: önce şartnamenin üst puntosu; sığmazsa yatay sıkıştırma (dar fontta ≥ %85, normalde ≥ %70), sonra punto küçültme (alt sınırın altına düşerse "sığdırma notu"). Sıfırlar eğik çizgili.
- Etiket tipi yazısı G1 sağında, QR'ın 4 modüllük sessiz alanının altında (y ≥ 2.80 tasarım birimi).

## 6. Denetim (`checker.py`) – bulgu seviyeleri

**HATA**: QR okunamıyor / başlık-kapanış yanlış • tanımsız DI • kullanımdan kalkmış DI (C, 18D) • tekrarlanan DI • DI ile değer arasında boşluk • şablonda zorunlu DI eksik (L, 1L, N/20L için "boş değerle kalmalı" notu) • zorunlu DI'ın değeri boş • birden fazla seri DI • seri DI ↔ etiket tipi uyuşmazlığı (tip G1/A1 yazısından, görsellerde dosya adından) • biçim (P/B'de tire, Q/Z baştaki sıfır, tarih YYMMDD, uzunluk sınırları) • EU/SA'da ASN barkodu yok • seri barkodu yok/uyuşmuyor • X boyutu, seri barkod yüksekliği, barkod sessiz alanı • QR boyutu/modül • okunur yazı ↔ QR uyuşmazlığı • blok başlığı eksik • müşteri adı FORD ile başlamıyor • Türkçe karakter • GS1/FNC1 Code 128 • Mixed-Master/ILVS: P veya Q değer taşıyor • Mixed-Master/ILVS: 1D seri barkodu DI'sız (tip G1 yazısından veya dosya adından). Diğer tiplerde P/Q DI'ı yoksa hata; değeri boşsa hata, Mixed (5S) hariç.

**UYARI**: 1D seri barkodu DI içeriyor (Container/Master/Mixed'de DI'sız beklenir) • QR hata düzeltmesi Q dışında (L/M ise hata) • QR sessiz alanı < 3 modül • konum (blok dışında) • yazı yüksekliği küçük • ağırlık yanında birim yok • raster < 300 DPI • dosya adındaki tedarikçi kodu QR ile uyuşmuyor.

**BİLGİ**: dosyada birden fazla etiket (sertifikasyonda her etiket ayrı dosya) • dosya adı önerisi `KOD_Container/_Master/_MixedMaster` • görselde okunur yazı kontrolü yapılmaz (yalnız metin içeren PDF'lerde).

Kategoriler (arayüz kontrol listesi): QR veri yapısı, Seri numarası, Barkodlar, Okunur yazılar, Ölçü ve yerleşim, Dosya / sertifikasyon.

## 7. Sertifikasyon ve gönderim

- Her etiket tipi ayrı PDF (raster ise ≥ 300 dpi), ad: `<TedarikçiKodu>_Container|Master|Mixed|MixedMaster|ILVSMixedMaster.pdf` (`certification_filename`).
- Gönderim MGTL@ford.com; düzeltme 3 iş günü; sorular ayrı e-postada.
- Karışık yükte Mixed-Master Load List: başlıkta ASN, fabrika, dock, tedarikçi (`V` barkodu); her parça için `P<parça>`, `Q<toplam>` ve kutu sayısı Code 128 barkodları (`build_load_list`).
