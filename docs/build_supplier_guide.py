"""Tedarikçi ERP kurulum rehberi (Avrupa sevkiyatları) – PDF üretir.

    python docs/build_supplier_guide.py
Çıktı: docs/Ford_GTL_ERP_Kurulum_Rehberi_Avrupa.pdf
Örnek etiketler uygulamanın kendi etiket motoruyla çizilir (gtl.core), böylece doküman ile program aynı kuralları kullanır.
"""
from __future__ import annotations

import io
import os
import sys
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402
from reportlab.platypus import (CondPageBreak, Image as RLImage, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,  # noqa: E402
                                Spacer, Table, TableStyle)

from gtl.checker import STANDARDS, regions_for  # noqa: E402
from gtl.core import FONT_DIR, label_preview_png, qr_elements, qr_payload, readable, setup_fonts, validate_row  # noqa: E402
from gtl.store import DEFAULT_SETTINGS  # noqa: E402

OUT = os.path.join(ROOT, "docs", "Ford_GTL_ERP_Kurulum_Rehberi_Avrupa.pdf")
NAVY, PRIMARY, TITLE, MUTED = colors.HexColor("#0b2a5b"), colors.HexColor("#1559d6"), colors.HexColor("#0b1f44"), colors.HexColor("#5b667a")
OK, WARN, ERR = colors.HexColor("#2e9e5b"), colors.HexColor("#e8930c"), colors.HexColor("#d93b3b")
LINE, BG = colors.HexColor("#e3e7ef"), colors.HexColor("#f3f5f9")
TINT = {"info": (colors.HexColor("#e8effd"), PRIMARY), "ok": (colors.HexColor("#e6f5ec"), OK),
        "warn": (colors.HexColor("#fff3dd"), WARN), "err": (colors.HexColor("#fde8e8"), ERR)}

setup_fonts()
F, FB = "LS", "LS-Bold"
# Liberation Sans'ta olmayan semboller (✓ ✗ ☐ ▽) Segoe UI Symbol ile basılır
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402

SYM_CHARS = "✓✗☐▽"
try:
    pdfmetrics.registerFont(TTFont("SYM", r"C:\Windows\Fonts\seguisym.ttf"))
    SYM = "SYM"
except Exception:
    SYM = None


def fix(t: str) -> str:
    if not SYM:
        return t
    for ch in SYM_CHARS:
        t = t.replace(ch, "<font name='%s'>%s</font>" % (SYM, ch))
    return t
S = {
    "body": ParagraphStyle("body", fontName=F, fontSize=9.6, leading=13.6, textColor=colors.HexColor("#14213d"), spaceAfter=5),
    "small": ParagraphStyle("small", fontName=F, fontSize=8.2, leading=11, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName=F, fontSize=8.1, leading=10.4),
    "cellb": ParagraphStyle("cellb", fontName=FB, fontSize=8.1, leading=10.4),
    "head": ParagraphStyle("head", fontName=FB, fontSize=8.1, leading=10.4, textColor=colors.white),
    "h1": ParagraphStyle("h1", fontName=FB, fontSize=17, leading=21, textColor=TITLE, spaceBefore=2, spaceAfter=4),
    "h2": ParagraphStyle("h2", fontName=FB, fontSize=12, leading=15, textColor=TITLE, spaceBefore=8, spaceAfter=4),
    "sub": ParagraphStyle("sub", fontName=F, fontSize=10, leading=14, textColor=MUTED, spaceAfter=8),
    "mono": ParagraphStyle("mono", fontName="Courier", fontSize=8.3, leading=11.2, textColor=colors.HexColor("#14213d")),
    "bul": ParagraphStyle("bul", fontName=F, fontSize=9.6, leading=13.4, leftIndent=12, bulletIndent=2, spaceAfter=2),
}
W = A4[0] - 36 * mm  # içerik genişliği


def P(t, st="body"):
    return Paragraph(fix(t), S[st])


def bullets(items):
    return [Paragraph(fix(t), S["bul"], bulletText="•") for t in items]


def table(rows, widths, head=True, zebra=True, styles=()):
    data = []
    for i, r in enumerate(rows):
        data.append([c if not isinstance(c, str) else Paragraph(fix(c), S["head"] if (head and i == 0) else S["cell"]) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
          ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
          ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if head:
        st.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    if zebra:
        for i in range(1 if head else 0, len(rows)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f9fc")))
    t.setStyle(TableStyle(st + list(styles)))
    return t


def callout(kind, title, text):
    bg, fg = TINT[kind]
    icon = {"info": "i", "ok": "✓", "warn": "!", "err": "✗"}[kind]
    body = Paragraph(fix("<font name='%s' color='%s'>%s</font><br/>%s" % (FB, fg.hexval().replace("0x", "#"), escape(title), text)), S["body"])
    ic = Paragraph("<font name='%s' size='13' color='white'>%s</font>" % (SYM if icon in SYM_CHARS and SYM else FB, icon),
                   ParagraphStyle("ic", alignment=TA_CENTER, leading=15))
    t = Table([[ic, body]], colWidths=[9 * mm, W - 9 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), fg), ("BACKGROUND", (1, 0), (1, 0), bg), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (1, 0), (1, 0), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return KeepTogether([t, Spacer(1, 6)])


def step(n, title, subtitle, need=70):
    num = Paragraph("<font name='%s' size='15' color='white'>%s</font>" % (FB, n), ParagraphStyle("n", alignment=TA_CENTER, leading=18))
    tx = Paragraph("<font name='%s' size='16' color='#0b1f44'>%s</font><br/><font name='%s' size='9.5' color='#5b667a'>%s</font>"
                   % (FB, escape(title), F, escape(subtitle)), ParagraphStyle("st", leading=17))
    t = Table([[num, tx]], colWidths=[13 * mm, W - 13 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), PRIMARY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (1, 0), (1, 0), 10), ("LINEBELOW", (0, 0), (-1, 0), 1.2, PRIMARY),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return [CondPageBreak(need * mm), Spacer(1, 4), t, Spacer(1, 8)]


def img(png_bytes, width):
    im = Image.open(io.BytesIO(png_bytes))
    h = width * im.height / im.width
    return RLImage(io.BytesIO(png_bytes), width=width, height=h)


# ------------------------------------------------------------------ örnek veriler (Avrupa, 6x8 / A5)
O = dict(DEFAULT_SETTINGS, region="EU", label_size="auto")
BASE = dict(supplier="AB12C", supplier_name="ORNEK TEDARIKCI AS", cust_code="XY99Z", customer="FORD OTOSAN GOLCUK",
            part="LB5C-3B477-AA", description="BRACKET ASSY", quantity="65", container="KLT6415", gross_weight="130",
            weight_unit="KG", storage_loc="25L", dock_code="KM", delivery_doc="10867530", label_date="27AUG2026")


def example(label_type, serial="945654145", **kw):
    n, err, _ = validate_row(dict(BASE, label_type=label_type, **kw), "EU")
    assert not err, err
    n["serial"] = serial
    n["_payload"] = qr_payload(n)
    return n


EX = {"CONTAINER": example("CONTAINER", "945654145"), "MASTER": example("MASTER", "945654146", quantity="390", gross_weight="812"),
      "MIXED": example("MIXED", "945654148"),
      # Mixed-Master: karışık yükün tamamı – parça no, açıklama ve miktar YOK (Ford GTL geri bildirimi)
      "MIXED-MASTER": example("MIXED-MASTER", "945654147", part="", description="", quantity="", gross_weight="260")}


def label_png(n, dpi=190):
    return label_preview_png(n, O, dpi)


def annotated_blocks(n):
    """Blok sınırlarını ve adlarını etiket görüntüsünün üzerine çizer."""
    im = Image.open(io.BytesIO(label_png(n, 150))).convert("RGBA")
    W_, H_ = im.size
    regs = regions_for(STANDARDS["a5"])
    names = {"A1": "A1 Tedarikçi", "A2": "A2 Müşteri", "B1": "B1 Parça", "C1": "C1 Stok yeri", "C2": "C2 Miktar",
             "D1": "D1 ASN + barkod", "E1": "E1 Tarih / Kap / Ağırlık", "F1": "F1 Seri barkodu", "H1": "H1 QR kod",
             "G1": "G1 Lot / Tip", "F2": "F2 Seri / Dock"}
    cols = {"A1": (21, 89, 214), "A2": (46, 158, 91), "B1": (232, 147, 12), "C1": (124, 77, 255), "C2": (0, 150, 170),
            "D1": (217, 59, 59), "E1": (90, 110, 30), "F1": (200, 60, 150), "H1": (11, 42, 91), "G1": (120, 90, 40), "F2": (60, 60, 60)}
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    font = ImageFont.truetype(os.path.join(FONT_DIR, "sansBold.ttf"), 17)
    for k, (x0, y0, x1, y1) in regs.items():
        if k not in names:
            continue
        if k == "F1":
            x1 = 0.53
        box = [x0 * W_ + 2, y0 * H_ + 2, x1 * W_ - 2, y1 * H_ - 2]
        c = cols[k]
        d.rectangle(box, fill=c + (28,), outline=c + (255,), width=3)
        tw = d.textlength(names[k], font=font)
        tx, ty = box[0] + 4, box[1] + 4
        if k in ("D1", "E1", "F1", "C1", "C2"):
            tx = box[2] - tw - 10
        if k == "G1":
            ty = box[1] + 4
        d.rounded_rectangle([tx - 4, ty - 2, tx + tw + 4, ty + 21], radius=4, fill=c + (235,))
        d.text((tx, ty), names[k], fill="white", font=font)
    out = Image.alpha_composite(im, ov).convert("RGB")
    b = io.BytesIO()
    out.save(b, "PNG")
    return b.getvalue()


def payload_table(n):
    meaning = {"P": ("Parça numarası", "Ön ek, gövde, sonek arasında BOŞLUK"), "Q": ("Miktar", "Sadece rakam, baştaki sıfırsız"),
               "V": ("Tedarikçi kodu (GSDB)", "5 karakter"), "D": ("Etiket tarihi", "YYAAGG (27AUG2026 → 260827)"),
               "8V": ("Müşteri (Ford fabrika) kodu", "5 karakter"), "B": ("Kap / ambalaj no", "Taban ve sonek arasında BOŞLUK"),
               "Z": ("Brüt ağırlık", "Tam sayı, birim yazılmaz"), "L": ("Stok yeri", "Ford EDI'de yoksa DI kalır, değer boş"),
               "1L": ("Dock kodu", "Ford EDI'de yoksa DI kalır, değer boş"), "N": ("Teslimat belgesi / ASN no", "Avrupa'da zorunlu, maks 8"),
               "S": ("Seri no – Container", ""), "M": ("Seri no – Master / Mixed-Master", ""), "5S": ("Seri no – Mixed", "")}
    rows = [["Sıra", "DI", "Değer", "Anlamı", "Kural"]]
    for i, (di, v) in enumerate(qr_elements(n), start=1):
        m = meaning.get(di, ("", ""))
        rows.append([str(i), "<font name='Courier-Bold'>%s</font>" % di, "<font name='Courier'>%s</font>" % (escape(v) or "<i>(boş)</i>"), m[0], m[1]])
    return table(rows, [10 * mm, 12 * mm, 38 * mm, 50 * mm, W - 110 * mm])


# ------------------------------------------------------------------ sayfa çerçevesi
class Canvas(rl_canvas.Canvas):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._pages)
        for st in self._pages:
            self.__dict__.update(st)
            if self._pageNumber > 1:
                self.setFillColor(NAVY)
                self.rect(0, A4[1] - 9 * mm, A4[0], 9 * mm, stroke=0, fill=1)
                self.setFont(FB, 8)
                self.setFillColor(colors.white)
                self.drawString(18 * mm, A4[1] - 6 * mm, "Ford GTL Etiketi – ERP Kurulum Rehberi (Avrupa Sevkiyatları)")
                self.drawRightString(A4[0] - 18 * mm, A4[1] - 6 * mm, "BAO-1122-L • Temmuz 2026")
                self.setFont(F, 7.5)
                self.setFillColor(MUTED)
                self.drawString(18 * mm, 10 * mm, "Kaynak: Ford BAO-1122-L (01.07.2026), GTL Technical Requirements & FAQ, GTL Technical Checks, Label Quick Reference Guide")
                self.drawRightString(A4[0] - 18 * mm, 10 * mm, "Sayfa %d / %d" % (self._pageNumber, n))
            super().showPage()
        super().save()


def cover(c, doc):
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, A4[1] - 118 * mm, A4[0], 118 * mm, stroke=0, fill=1)
    c.setFillColor(PRIMARY)
    c.rect(0, A4[1] - 121 * mm, A4[0], 3 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(F, 12)
    c.drawString(20 * mm, A4[1] - 30 * mm, "TEDARİKÇİ KILAVUZU")
    c.setFont(FB, 30)
    c.drawString(20 * mm, A4[1] - 50 * mm, "Ford GTL Etiketi")
    c.drawString(20 * mm, A4[1] - 63 * mm, "ERP Kurulum Rehberi")
    c.setFont(F, 15)
    c.drawString(20 * mm, A4[1] - 78 * mm, "Avrupa sevkiyatları için adım adım uygulama")
    c.setFont(F, 10)
    c.setFillColor(colors.HexColor("#b9c6df"))
    c.drawString(20 * mm, A4[1] - 100 * mm, "Dayanak: Ford BAO-1122-L Shipping Parts / Identification Label Standard (Global), 1 Temmuz 2026")
    c.drawString(20 * mm, A4[1] - 106 * mm, "ve Ford GTL sertifikasyon dokümanları (Eylül 2026)")
    c.restoreState()


# ------------------------------------------------------------------ içerik
TOC = ["Hangi etiket tiplerine ihtiyacınız olduğunu belirleyin", "Etiket boyutu, kağıt ve yazıcıyı ayarlayın",
       "ERP'de etiket alanlarını (veriyi) hazırlayın", "Etiket yerleşimini (şablonu) çizin", "Code 128 barkodları ekleyin",
       "QR kod veri dizisini oluşturun", "Seri numarası sayacını kurun", "Karışık (mixed) yükleri ayarlayın",
       "Test edin ve son kontrolü yapın", "Ford'a sertifikasyon için gönderin"]
STEP_TITLES = ["Etiket tiplerinizi belirleyin", "Etiket boyutu, kağıt ve yazıcı", "ERP'de etiket alanlarını hazırlayın",
               "Etiket yerleşimini (şablonu) çizin", "Code 128 barkodları ekleyin", "QR kod veri dizisini oluşturun",
               "Seri numarası sayacını kurun", "Karışık (mixed) yükleri ayarlayın", "Test edin ve son kontrolü yapın",
               "Ford'a sertifikasyon için gönderin"]


def build(pages=None):
    pages = pages or {}
    st = []
    st.append(Spacer(1, 112 * mm))
    st.append(P("Bu rehber kimin için?", "h2"))
    st.append(P("Ford'un <b>Avrupa</b> fabrikalarına parça gönderen tedarikçilerin, sevkiyat etiketini kendi ERP / WMS / etiket "
                "yazılımlarında kurmakla görevli çalışanları için hazırlanmıştır. Etiket veya barkod konusunda ön bilgi gerekmez. "
                "Rehberi baştan sona bir kez okuyup adımları sırayla uygulamanız yeterlidir."))
    st.append(P("Sonunda elinizde ne olacak?", "h2"))
    st += bullets(["ERP'nizden otomatik basılan, Ford'un 2026 standardına (BAO-1122-L) uyan <b>Container</b>, <b>Master</b> ve gerekiyorsa "
                   "<b>Mixed / Mixed-Master</b> etiketleri",
                   "Ford'un okuyucularının sorunsuz okuyacağı <b>QR kod</b> ve <b>Code 128 barkodlar</b>",
                   "Ford GTL ekibine sertifikasyon için gönderilmeye hazır etiket dosyaları"])
    st.append(Spacer(1, 6))
    plan = [["Adım", "Yapılacak iş", "Sayfa"]] + [[str(i + 1), t, str(pages.get(i + 1, "…"))] for i, t in enumerate(TOC)]
    st.append(table(plan, [14 * mm, W - 34 * mm, 20 * mm]))
    st.append(PageBreak())

    # ---------------------------------------------------- temel kavramlar
    st.append(P("Başlamadan önce: 2 dakikada temel kavramlar", "h1"))
    st.append(P("Rehberde geçen birkaç terimi bilmeniz yeterli. Hepsi aşağıda, örnekleriyle:", "sub"))
    st.append(table([["Terim", "Ne demek?", "Örnek"],
                     ["GTL etiketi", "Ford'un tüm dünyada kullandığı standart sevkiyat etiketi (Global Transport Label).", "Her kutu ve paletin üzerindeki beyaz etiket"],
                     ["Blok", "Etiketin bölümleri. Her bilginin etikette sabit bir yeri vardır (A1, A2, B1 … H1).", "B1 = parça numarası bölümü"],
                     ["QR kod", "Sağ üstteki kare karekod. Etiketteki tüm bilgileri tek seferde okutur.", "Ford fabrikası bunu okutarak malı kabul eder"],
                     ["Code 128", "Çizgili (1 boyutlu) barkod türü. Etikette seri no ve ASN için kullanılır.", "Sol alttaki çizgili barkod"],
                     ["DI (Data Identifier)", "QR içinde her bilginin başına eklenen kısa harf kodu. Okuyucuya bilginin ne olduğunu söyler.", "Q65 → Q = miktar, 65 = değer"],
                     ["GSDB kodu", "Ford'un firmalara verdiği 5 karakterlik kod. Sizin kodunuz ve Ford fabrikasının kodu ayrı ayrıdır.", "Tedarikçi: AB12C • Fabrika: XY99Z"],
                     ["ASN / Teslimat belgesi no", "Sevkiyat için Ford'a gönderdiğiniz elektronik sevk bildiriminin (irsaliye) numarası.", "10867530"],
                     ["EDI / çağrı (call-off)", "Ford'un size elektronik olarak gönderdiği sipariş/çağrı verisi. Stok yeri ve dock kodu buradan gelir.", "Stok yeri 25L, dock KM"],
                     ["Seri numarası", "Her etikete verilen benzersiz numara. 365 gün içinde aynı fabrikaya tekrar verilemez.", "945654145"],
                     ["Container / Master / Mixed", "Etiket tipleri: tek kap, aynı parçadan oluşan palet, farklı parçalardan oluşan palet.", "Adım 1'de açıklanıyor"]],
                    [33 * mm, 92 * mm, W - 125 * mm]))
    st.append(Spacer(1, 8))
    st.append(callout("warn", "Etiket dili sadece İngilizce",
                      "Etikette Türkçe karakter (Ş, Ğ, Ü, İ, Ö, Ç, ı) kullanılamaz. Firma adı, açıklama gibi alanlarda bu harfleri "
                      "S, G, U, I, O, C karşılıklarıyla yazdırın. Ay kısaltmaları da İngilizcedir (AUG, OCT, DEC…). "
                      "Ayrıca <b>% / $ +</b> karakterleri etiketin hiçbir yerinde kullanılamaz."))

    # ---------------------------------------------------- adım 1
    st += step(1, "Etiket tiplerinizi belirleyin", "Yalnızca gerçekten kullandığınız tipleri kurmanız ve sertifikalandırmanız yeterli")
    st.append(table([["Etiket tipi", "Ne zaman kullanılır?", "Seri no tanımlayıcısı (DI)", "Etikette yazan tip"],
                     ["<b>Container</b>", "Tek bir kutu / kasa / kap. Her kabın üzerine.", "<b>S</b> (veya 3S)", "(yazı yok)"],
                     ["<b>Master</b>", "Aynı parça numarasından oluşan palet / yük. Paletin streç filminin <b>üzerine</b>.", "<b>M</b> (veya 4S)", "MASTER"],
                     ["<b>Mixed</b>", "Karışık yükteki her bir kutu / kap. Kutunun kendi parça numarası ve miktarıyla.", "<b>5S</b>", "MIXED"],
                     ["<b>Mixed-Master</b>", "Farklı parça numaralarından oluşan karışık yükün (paletin) <b>tamamı</b>. "
                      "Parça numarası ve miktar <b>taşımaz</b>.", "<b>M</b> (veya 4S)", "MIXED MASTER"]],
                    [28 * mm, 72 * mm, 34 * mm, W - 134 * mm]))
    st.append(Spacer(1, 6))
    st.append(callout("info", "Örnek", "Paletinizde 6 kutu aynı parça var: 6 kutunun her birine <b>Container</b> etiketi (her birinin seri numarası farklı) "
                                       "+ paletin üzerine 1 adet <b>Master</b> etiketi. Container ve palet etiketleri, kabın/yükün <b>iki bitişik yüzüne</b> "
                                       "birer adet yapıştırılır."))
    st.append(callout("warn", "Seri DI'ı karıştırmayın", "Master etiketinde <b>S</b>, Container etiketinde <b>M</b> kullanmak en sık rastlanan sertifikasyon "
                                                        "hatasıdır. QR kodda her zaman <b>tam olarak bir</b> seri numarası bulunur. ILVS (G) tipi yalnızca Kuzey Amerika "
                                                        "içindir, Avrupa'da kullanılmaz."))

    # ---------------------------------------------------- adım 2
    st += step(2, "Etiket boyutu, kağıt ve yazıcı", "Avrupa standardı: 6 × 8 inç / A5")
    st.append(table([["Konu", "Kural"],
                     ["Etiket boyutu", "<b>203,2 × 148,08 mm</b> (6 × 8 inç, ISO A5). Avrupa'ya giden sevkiyatlarda standart boyut budur."],
                     ["Küçük kaplar", "Etiket sığmıyorsa yarım yükseklikte <b>kutu etiketi</b> (203,2 × 74,04 mm) kullanılabilir; içerik daha azdır."],
                     ["Kağıt ve renk", "Beyaz kağıt, siyah baskı. Renkli etiket özel yazılı onay gerektirir. Kırmızı/yeşil tonlardan kaçının."],
                     ["Yapıştırıcı", "İade edilen (returnable) kaplarda iz bırakmadan sökülebilen; tek kullanımlıkta kırışmayan yapıştırıcı."],
                     ["Yazdırma ölçeği", "Etiket şablonu ve yazıcı sürücüsü <b>%100 / gerçek boyut</b> olmalı. 'Sayfaya sığdır' kullanmayın – barkod ölçüleri bozulur."],
                     ["Yazıcı çözünürlüğü", "En az 203 dpi termal yazıcı; 300 dpi önerilir. Barkod çizgileri net ve kesintisiz basılmalı."],
                     ["Yerleştirme", "Kabın iki bitişik yüzüne, alt kenar zemine paralel, etiketin üst kenarı zeminden en fazla 50 cm (20 inç) yukarıda."]],
                    [32 * mm, W - 32 * mm]))

    # ---------------------------------------------------- adım 3
    st += step(3, "ERP'de etiket alanlarını hazırlayın", "Her alan için ERP'nizde bir veri kaynağı tanımlayın")
    st.append(P("Aşağıdaki tabloyu ERP ekibinizle satır satır gözden geçirin. <b>Zorunlu</b> sütununda 'Evet' olan her alan için ERP'nizde "
                "bir veri kaynağı (ana veri, sipariş, sevkiyat veya EDI alanı) eşleştirin. <b>Maks</b> sütunu, alanın alabileceği en fazla karakter sayısıdır."))
    rows = [["Etiket alanı (başlık)", "Blok", "QR DI", "Zorunlu", "Maks", "Biçim / kural", "ERP'deki kaynağı", "Örnek"],
            ["Tedarikçi kodu<br/>SUPP (V)", "A1", "V", "Evet", "5", "Ford GSDB kodunuz", "Sabit (firma ana verisi)", "AB12C"],
            ["Tedarikçi adı", "A1", "—", "Evet", "35", "Tek satır, İngilizce karakter", "Firma ana verisi", "ORNEK TEDARIKCI AS"],
            ["Müşteri fabrika adı<br/>TO", "A2", "—", "Evet", "30", "<b>FORD</b> ile başlamalı", "Sevk adresi / müşteri ana verisi", "FORD OTOSAN GOLCUK"],
            ["Müşteri kodu<br/>CUST", "A2", "8V", "Evet", "5", "Ford fabrika GSDB kodu", "Müşteri ana verisi / EDI", "XY99Z"],
            ["Parça açıklaması", "B1", "—", "Evet*", "36", "İngilizce", "Malzeme ana verisi", "BRACKET ASSY"],
            ["Parça numarası<br/>PART (P)", "B1", "P", "Evet*", "30", "Ford numarası: ön ek-gövde-sonek", "Malzeme / müşteri malzeme no", "LB5C-3B477-AA"],
            ["Stok yeri<br/>STR LOC 1", "C1", "L", "EDI'de varsa", "10", "Ford EDI'den gelir; yoksa boş", "EDI (call-off) alanı", "25L"],
            ["Miktar<br/>QTY (Q)", "C2", "Q", "Evet*", "6", "Rakam, baştaki sıfırsız", "Sevk edilen miktar", "65"],
            ["Ölçü birimi", "C2", "—", "EA/PC değilse", "3", "Sadece yazı; barkoda girmez", "Malzeme ana verisi", "(EA ise boş)"],
            ["ASN / teslimat belgesi<br/>DELIVERY DOC/ASN NUMBER (N)", "D1", "N", "Evet (Avrupa)", "8", "Yazı + Code 128 barkod", "Sevkiyat / ASN numarası", "10867530"],
            ["Etiket tarihi<br/>DATE", "E1", "D", "Evet", "9", "Etikette 27AUG2026, QR'da 260827", "Etiketin basıldığı gün", "27AUG2026"],
            ["Kap / ambalaj no<br/>CONTAINER", "E1", "B", "Evet", "8+5", "Taban (Avrupa maks 8) - sonek (maks 5)", "Ambalaj ana verisi (onaylı form 1271)", "KLT6415"],
            ["Brüt ağırlık<br/>GROSS WGT", "E1", "Z", "Evet", "10", "Tam sayı + KG; 1'den küçükse 1", "Sevkiyat ağırlığı (yukarı yuvarlayın)", "130 KG"],
            ["Seri numarası<br/>SERIAL NO (S)", "F1+F2", "S / M / 5S", "Evet", "9", "Benzersiz, harf/rakam", "ERP sayaç (Adım 7)", "945654145"],
            ["Dock kodu<br/>DOCK CODE", "F2", "1L", "EDI'de varsa", "2", "Ford EDI'den gelir; yoksa boş", "EDI (call-off) alanı", "KM"],
            ["Etiket tipi", "G1", "—", "Master / Mixed", "—", "MASTER, MIXED, MIXED MASTER", "Etiket şablonu seçimi", "MASTER"],
            ["QR kod", "H1", "—", "Evet", "—", "Adım 6'ya bakın", "Yukarıdaki alanlardan üretilir", "—"]]
    st.append(table(rows, [31 * mm, 11 * mm, 13 * mm, 15 * mm, 9 * mm, 37 * mm, 30 * mm, W - 146 * mm]))
    st.append(P("* <b>Mixed-Master</b> etiketinde parça numarası, açıklama ve miktar <b>basılmaz</b> ve QR'a değer olarak yazılmaz "
                "(bloklar boş kalır); <b>Mixed</b> etiketinde boş bırakılabilir. Ayrıntı Adım 8'de.", "small"))
    st.append(Spacer(1, 6))
    st.append(P("İsteğe bağlı / koşullu alanlar", "h2"))
    st.append(table([["Alan", "Blok", "QR DI", "Ne zaman?", "Maks"],
                     ["Eng. Alert (mühendislik uyarısı)", "A2", "—", "Ford fabrikası yazılı/sözlü isterse; iptal edilene kadar", "9"],
                     ["Made in (menşei ülke)", "A2", "—", "Fabrika veya gümrük isterse", "20"],
                     ["Tedarikçi parça no SUPP PART (1P)", "A2", "1P", "İsteğe bağlı (iç takip)", "20"],
                     ["Ters üçgen ▽ (kontrol parçası)", "B1", "—", "Parça Ford dokümanında emniyet/kontrol parçasıysa ZORUNLU. Barkoda girmez.", "—"],
                     ["Part control number (CTRL)", "C1", "—", "Ford atadıysa; Avrupa'da 2 karakter", "2"],
                     ["FINIS / GPIRS", "C2", "—", "Yedek parça (FINIS) veya prototip siparişi (GPIRS); sadece yazı", "7 / 10"],
                     ["Lot / Batch, Shift, W/C", "G1", "1T (lot)", "İsteğe bağlı; kontrol parçalarında lot takibi gerekir", "13 / 1 / 5"],
                     ["Son kullanma tarihi EXP DATE", "F2", "15D", "Raf ömürlü parçalarda zorunlu", "9"],
                     ["CASH tarihi", "F2", "14D", "Isıl işlem (CASH) görmüş malzemede", "9"]],
                    [50 * mm, 11 * mm, 16 * mm, W - 92 * mm, 15 * mm]))
    st.append(Spacer(1, 6))
    st.append(callout("info", "EDI'den gelmeyen alanlar", "Stok yeri (L) ve dock kodu (1L) Ford'un çağrısında (EDI 830/862 veya VDA/EDIFACT) gelmiyorsa "
                                                         "<b>uydurmayın, tahmin etmeyin</b>: etikette boş bırakın. QR kodda ise tanımlayıcı yine yazılır, değeri boş kalır (Adım 6)."))

    # ---------------------------------------------------- adım 4
    st += step(4, "Etiket yerleşimini (şablonu) çizin", "Her bilgi etikette sabit bir bloğa yerleşir", need=175)
    st.append(P("Aşağıdaki görsel, Avrupa (6×8 / A5) Container etiketinin bloklarını gösterir. ERP'nizin etiket tasarım aracında (ör. etiket "
                "tasarımcısı, SAP SmartForms/Adobe Forms, BarTender, NiceLabel, Zebra ZPL) bu yerleşimi kurun."))
    st.append(img(annotated_blocks(EX["CONTAINER"]), W))
    st.append(Spacer(1, 6))
    st.append(table([["Blok", "Konum (sol üstten, mm)", "İçerik ve başlık (başlıklar 8 LPB ≈ 2–3 mm yükseklik, BÜYÜK harf)"],
                     ["A1", "x 0–47,5 • y 0–25,9", "Başlık <b>SUPP (V)</b> + tedarikçi adı (küçük) + tedarikçi kodu (en büyük, kalın ≈ 12 mm)"],
                     ["A2", "x 47,5–107,7 • y 0–25,9", "<b>TO</b> + fabrika adı, <b>CUST</b> + müşteri kodu (kalın), isteğe bağlı ENG ALERT, MADE IN, SUPP PART (1P)"],
                     ["B1", "x 0–107,7 • y 25,9–87,4", "<b>PART (P)</b> + açıklama; parça no <b>3 satır</b>: ön ek sola, gövde ortaya, sonek sağa (kalın, ≥ 17 mm); gerekiyorsa ▽"],
                     ["C1 / C2", "y 87,4–105,2 (C1: x 0–47,5)", "<b>STR LOC 1</b> + stok yeri (kalın) • <b>QTY (Q)</b> + miktar (kalın, büyük), varsa birim sağda, FINIS/GPIRS"],
                     ["D1", "x 0–107,7 • y 105,2–120,4", "<b>DELIVERY DOC/ASN NUMBER (N)</b> + ASN no (kalın) + sağında ASN Code 128 barkodu"],
                     ["E1", "x 0–107,7 • y 120,4–135,4", "<b>DATE</b> + 27AUG2026 • <b>CONTAINER</b> + kap no • <b>GROSS WGT</b> + 130 KG (hepsi kalın)"],
                     ["F1", "sol alt • y 135,4–148", "Seri no Code 128 barkodu (≥ 9 mm yükseklik, iki yanında ≥ 6,4 mm boşluk)"],
                     ["F2", "sağ alt", "<b>SERIAL NO (S)</b> + seri no (kalın, büyük), varsa EXP DATE, sağ altta <b>DOCK CODE</b> + dock kodu (çok büyük)"],
                     ["G1", "sağ, QR altı", "isteğe bağlı LOT/BATCH, SHIFT, W/C • Master/Mixed etiketlerinde sağda MASTER / MIXED / MIXED MASTER"],
                     ["H1", "sağ üst • x 107,7–203,2", "QR kod: 65,7 × 64,7 mm (2,586 × 2,549 inç)"]],
                    [16 * mm, 42 * mm, W - 58 * mm]))
    st.append(Spacer(1, 6))
    st.append(callout("info", "Kalın yazılması gereken alanlar", "Stok yeri, miktar, ASN no, müşteri kodu, parça no, tedarikçi kodu, brüt ağırlık, kap no, seri no ve dock kodu "
                                                                "<b>kalın (bold)</b> basılır. Uzun parça numaraları küçültülmez; <b>dar (condensed) yazı tipi</b> kullanılır "
                                                                "(ör. Arial Narrow Bold). Yazı tipi sıfırı eğik çizgili (Ø) basabilmelidir."))
    st.append(callout("warn", "Parça numarası: yazıda tire / çizgi, barkodda boşluk", "Etikette parça no üç satıra bölünür (LB5C / 3B477 / AA) veya tireli yazılır (LB5C-3B477-AA). "
                                                                                     "QR ve barkod verisinde ise bölümler <b>boşlukla</b> ayrılır: <font name='Courier'>LB5C 3B477 AA</font>. "
                                                                                     "Aynı kural kap numarası için de geçerlidir (KLT64-A → <font name='Courier'>KLT64 A</font>)."))

    # ---------------------------------------------------- adım 5
    st += step(5, "Code 128 barkodları ekleyin", "Avrupa etiketinde iki çizgili barkod vardır")
    st.append(table([["Barkod", "Yeri", "Barkoda yazılacak veri", "Örnek veri", "Ölçü"],
                     ["Seri no barkodu", "F1 (sol alt)", "Container / Master / Mixed: seri numarası – <b>tanımlayıcı (S/M/5S) olmadan</b>",
                      "<font name='Courier'>945654145</font>", "Yükseklik ≥ 9 mm (0,35\")"],
                     ["Seri no barkodu – <b>Mixed-Master</b>", "F1 (sol alt)", "<b>M</b> (veya 4S) + seri numarası; M yalnızca barkodda, "
                      "altındaki yazıda <b>yok</b>", "<font name='Courier'>M945654147</font>", "Yükseklik ≥ 9 mm (0,35\")"],
                     ["ASN barkodu", "D1 (sağı)", "<b>N</b> + ASN numarası", "<font name='Courier'>N10867530</font>", "Yükseklik ≈ 7 mm, blok içinde"]],
                    [28 * mm, 22 * mm, 55 * mm, 28 * mm, W - 133 * mm]))
    st.append(Spacer(1, 6))
    st.append(P("Tüm Code 128 barkodları için ortak kurallar:", "h2"))
    st += bullets(["Barkod türü: <b>Code 128</b> (ISO/IEC 15417). Başka tür (Code 39, EAN vb.) kullanmayın. <b>GS1-128 / FNC1</b> modunu kapatın.",
                   "En ince çizgi genişliği (X boyutu): <b>0,254 – 0,432 mm</b> (0,010 – 0,017 inç). 203 dpi yazıcıda 3 nokta, 300 dpi'da 3–5 nokta.",
                   "Barkodun <b>iki yanında en az 6,4 mm (0,25\") boşluk</b> bırakın; bu alana yazı veya çizgi girmesin.",
                   "Barkod sola dayalı basılır; kontrol karakteri (checksum) Code 128'in standart kontrol karakteridir.",
                   "Barkodun altına/üstüne insan tarafından okunan yazı (HRI) basmanız gerekmez; seri no zaten F2'de büyük yazılır.",
                   "Baskı kalitesi en az <b>C</b> notu (ISO/IEC 15416) olmalı – çizgiler kopuk, silik veya taşmış olmamalı."])
    st.append(callout("warn", "Seri barkodunda tanımlayıcı yok", "Ford GTL sertifikasyon kontrolünde çizgili seri barkodu, QR'daki seri numarasının <b>sadece rakam kısmını</b> "
                                                               "içermelidir: QR'da <font name='Courier'>M945654145</font> → barkodda <font name='Courier'>945654145</font>. "
                                                               "Barkod programınızın başa kendiliğinden harf eklemediğini bir okuyucuyla okutup kontrol edin. "
                                                               "<b>Tek istisna Mixed-Master:</b> bu etikette barkod tanımlayıcıyla başlar "
                                                               "(<font name='Courier'>M945654147</font>), altındaki yazıda yine yalnızca rakamlar görünür."))

    # ---------------------------------------------------- adım 6
    st += step(6, "QR kod veri dizisini oluşturun", "En kritik adım: Ford'un okuyucuları bu diziyi birebir bekler")
    st.append(P("QR kod, etiketteki bilgileri <b>ISO/IEC 15434 Format 06</b> adlı standart bir dizi halinde taşır. Dizi şu parçalardan oluşur:"))
    st.append(table([["Parça", "Ne yazılır", "Bilgisayardaki karşılığı"],
                     ["Başlık", "<font name='Courier'>[)&gt;</font> + RS + <font name='Courier'>06</font> + GS", "[ = ASCII 91, ) = 41, &gt; = 62"],
                     ["Veri kayıtları", "DI + değer, aralarına <b>GS</b> (ör. <font name='Courier'>Q65</font> GS <font name='Courier'>VAB12C</font>)", "GS = ASCII 29 (onaltılık 1D)"],
                     ["Kapanış", "RS + EOT", "RS = ASCII 30 (1E), EOT = ASCII 4 (04)"]],
                    [28 * mm, 80 * mm, W - 108 * mm]))
    st.append(Spacer(1, 6))
    st.append(callout("err", "RS, GS, EOT birer kontrol karakteridir – yazı değildir",
                      "QR'a '&lt;GS&gt;' veya 'GS' harfleri yazılmaz; ASCII 29, 30 ve 4 kodlu görünmez karakterler eklenir. Örnekler: "
                      "<b>Zebra ZPL</b>: ^FH ile <font name='Courier'>_1D</font>, <font name='Courier'>_1E</font>, <font name='Courier'>_04</font> • "
                      "<b>Excel/VBA</b>: CHAR(29)/Chr(29) • <b>SQL</b>: CHAR(29) • <b>C#/Java</b>: \"\\u001D\" • <b>ABAP</b>: "
                      "cl_abap_conv_in_ce veya onaltılık 1D sabiti. Etiket programınızın bu karakterleri silmediğini Adım 9'daki gibi okutarak doğrulayın."))
    st.append(CondPageBreak(110 * mm))
    st.append(P("Ford QR şablonu (Avrupa)", "h2"))
    st.append(P("Veri kayıtlarını aşağıdaki sırayla oluşturun. Sıra sertifikasyonda zorunlu değildir, ancak bu şablon Ford'un örneğiyle aynıdır "
                "ve hiçbir zorunlu kaydı unutmamanızı sağlar:"))
    st.append(table([["Sıra", "DI", "Veri", "Değer yoksa"],
                     ["1", "P", "Parça no (bölümler arası boşluk)", "Mixed-Master'da <b>değersiz</b>: yalnızca P (Mixed'de boş olabilir)"],
                     ["2", "Q", "Miktar", "Mixed-Master'da <b>değersiz</b>: yalnızca Q (Mixed'de boş olabilir)"],
                     ["3", "V", "Tedarikçi kodu", "Her zaman dolu"],
                     ["4", "D", "Etiket tarihi YYAAGG", "Her zaman dolu"],
                     ["5", "8V", "Müşteri (fabrika) kodu", "Her zaman dolu"],
                     ["6", "B", "Kap no (boşlukla)", "Her zaman dolu"],
                     ["7", "Z", "Brüt ağırlık (tam sayı)", "Her zaman dolu"],
                     ["8", "L", "Stok yeri", "<b>DI kalır, değer boş:</b> <font name='Courier'>L</font>"],
                     ["9", "1L", "Dock kodu", "<b>DI kalır, değer boş:</b> <font name='Courier'>1L</font>"],
                     ["10", "N", "ASN numarası", "Avrupa'da zorunlu"],
                     ["11", "S / M / 5S", "Seri no (etiket tipine göre tek bir tanımlayıcı)", "Her zaman dolu"],
                     ["12+", "1P, 1T, 14D, 15D", "Tedarikçi parça no, lot, CASH tarihi, son kullanma (YYAAGG)", "Değer yoksa hiç yazılmaz"]],
                    [12 * mm, 26 * mm, 75 * mm, W - 113 * mm]))
    st.append(PageBreak())
    st.append(P("Örnek: Container etiketinin QR verisi, kayıt kayıt", "h2"))
    st.append(P("Okunabilsin diye kontrol karakterleri &lt;RS&gt;, &lt;GS&gt;, &lt;EOT&gt; olarak gösterilmiştir:"))
    st.append(Table([[Paragraph(escape(readable(EX["CONTAINER"]["_payload"])).replace("&lt;GS&gt;", "<font color='#d93b3b'>&lt;GS&gt;</font>"), S["mono"])]],
                    colWidths=[W], style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), BG), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                                                     ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])))
    st.append(Spacer(1, 6))
    st.append(payload_table(EX["CONTAINER"]))
    st.append(Spacer(1, 6))
    st.append(P("Etikette yazan ↔ QR'da yazan", "h2"))
    st.append(P("Görünüşleri farklı olsa da ikisi <b>aynı veriyi</b> temsil etmelidir. Sertifikasyonda bu eşleşme tek tek kontrol edilir:"))
    st.append(table([["Alan", "Etikette (insan okur)", "QR'da"],
                     ["Parça no", "LB5C / 3B477 / AA (3 satır) veya LB5C-3B477-AA", "<font name='Courier'>PLB5C 3B477 AA</font>"],
                     ["Miktar", "65", "<font name='Courier'>Q65</font>"],
                     ["Tedarikçi", "AB12C", "<font name='Courier'>VAB12C</font>"],
                     ["Tarih", "27AUG2026", "<font name='Courier'>D260827</font>"],
                     ["Fabrika", "XY99Z", "<font name='Courier'>8VXY99Z</font>"],
                     ["Seri no", "945654145 (başlıkta SERIAL NO (S))", "<font name='Courier'>S945654145</font>"],
                     ["Kap no", "KLT6415", "<font name='Courier'>BKLT6415</font>"],
                     ["Brüt ağırlık", "130 KG", "<font name='Courier'>Z130</font>"]],
                    [30 * mm, 75 * mm, W - 105 * mm]))
    st.append(Spacer(1, 6))
    st.append(P("QR kodun teknik ayarları", "h2"))
    st += bullets(["Boyut: <b>65,7 × 64,7 mm</b> (2,586 × 2,549 inç), modül (tek kare) ≈ 0,9 mm (0,035 inç). Kutu etiketinde en az 38 mm.",
                   "Hata düzeltme seviyesi: <b>Q</b> (%25). L veya M seçmeyin.",
                   "Kodlama: Byte / Binary mod (kontrol karakterleri korunur). Etrafında en az 4 modül genişliğinde boş alan bırakın.",
                   "Yeri: H1 bloğu (sağ üst)."])

    # ---------------------------------------------------- adım 7 & 8
    st += step(7, "Seri numarası sayacını kurun", "Her etiket benzersiz bir numara alır")
    st += bullets(["ERP'nizde etiket için ayrı bir <b>numara aralığı / sayaç</b> tanımlayın (ör. 000000001'den başlayan 9 haneli).",
                   "Aynı seri numarası <b>365 gün içinde</b> aynı Ford fabrikasına tekrar kullanılamaz. 9 hane bunu rahatça sağlar.",
                   "Seri no en fazla <b>9 karakter</b>, sadece harf ve rakam. Tanımlayıcı (S/M/5S) seri numarasının parçası değildir; QR'da başa eklenir.",
                   "Yeniden basılan (hasarlı) etiket aynı seri numarasıyla basılabilir; yeni bir kap için asla eski numara kullanılmaz.",
                   "Master etiketindeki miktar, paletteki tüm Container etiketlerinin toplamıdır; her Container ayrı seri numarası taşır."])
    st += step(8, "Karışık (mixed) yükleri ayarlayın", "Sadece farklı parça numaralarını aynı palette gönderiyorsanız")
    st += bullets(["Paletteki her kutuya kendi parça no, açıklama ve miktarıyla <b>Mixed</b> etiketi (seri DI <b>5S</b>, G1'de MIXED yazısı) basılır.",
                   "Yükün (paletin) tamamına bir <b>Mixed-Master</b> etiketi (seri DI <b>M</b> veya 4S, G1'de MIXED MASTER) basılır. Bu etiket birçok parça "
                   "numarasını kapsadığı için <b>parça numarası, açıklama ve miktar taşımaz</b>: PART (P) ve QTY (Q) blokları boş kalır, QR'da P ve Q "
                   "tanımlayıcıları değersiz yazılır (<font name='Courier'>P&lt;GS&gt;Q&lt;GS&gt;V…</font>). Brüt ağırlık, kap no, ASN ve diğer alanlar normal doldurulur.",
                   "Mixed-Master'ın F1 seri barkoduna seri DI eklenir: <font name='Courier'>M945654147</font>. Barkodun altındaki yazıda yalnızca "
                   "<font name='Courier'>945654147</font> görünür.",
                   "Yüke ayrıca bir <b>yükleme listesi</b> (Mixed-Master Load List) eklenir: başlıkta ASN, fabrika kodu, dock ve tedarikçi kodu; her parça için "
                   "parça no (P), toplam miktar (Q) ve kutu sayısı – hem yazıyla hem 12,7 mm yüksekliğinde Code 128 barkodla."])
    st.append(Spacer(1, 4))
    st.append(callout("warn", "Ford GTL sertifikasyon geri bildirimi",
                      "Parça numarası ve miktar içeren Mixed-Master etiketleri sertifikasyonda <b>reddedilmektedir</b> (P=S1TB S11779 AA, Q=130 gibi). "
                      "Ayrıca seri barkodu M tanımlayıcısı olmadan (yalnızca 000000006) basılan Mixed-Master etiketleri için de düzeltme istenmektedir."))

    # ---------------------------------------------------- adım 9
    st += step(9, "Test edin ve son kontrolü yapın", "Ford'a göndermeden önce her etiket tipini bu listeyle kontrol edin")
    st.append(P("Telefonunuzdaki herhangi bir QR / barkod okuyucu uygulamasıyla (veya el terminaliyle) etiketi okutun ve aşağıdakileri işaretleyin:"))
    chk = [["", "Kontrol", "Nasıl anlaşılır?"],
           ["☐", "QR kod okunuyor", "Okuyucu hata vermeden bir metin döndürüyor"],
           ["☐", "Başlık ve kapanış doğru", "Metin [)&gt; ile başlıyor, 06'dan sonra veriler geliyor; sonunda RS + EOT var (okuyucuda genelde görünmez)"],
           ["☐", "Kontrol karakterleri gerçek", "Metinde '&lt;GS&gt;' yazısı GÖRÜNMÜYOR; kayıtlar arasında görünmez ayraç var"],
           ["☐", "Zorunlu tanımlayıcıların hepsi var", "P, Q, V, D, 8V, B, Z, L, 1L, N ve bir seri DI'ı (Adım 6 tablosu)"],
           ["☐", "Tek bir seri DI'ı, doğru tipte", "Container → S, Master ve Mixed-Master → M, Mixed → 5S"],
           ["☐", "Mixed-Master'da parça no / miktar yok", "QR'da P ve Q değersiz; PART ve QTY blokları boş; seri barkodu M ile başlıyor"],
           ["☐", "Tekrar eden / tanımsız DI yok", "Aynı tanımlayıcı iki kez yok; C veya 18D gibi kullanılmayan kodlar yok"],
           ["☐", "DI ile değer bitişik", "Q65 doğru, 'Q 65' yanlış"],
           ["☐", "Tarih YYAAGG", "D260827 doğru; D27082026 yanlış"],
           ["☐", "Parça ve kap no boşluklu", "PLB5C 3B477 AA doğru; PLB5C-3B477-AA yanlış"],
           ["☐", "QR ↔ etiket aynı", "Miktar, tedarikçi, tarih, fabrika, seri no ve parça no yazılarla birebir aynı"],
           ["☐", "Seri barkodu doğru", "Çizgili barkod okutulunca sadece 945654145 gibi seri no geliyor"],
           ["☐", "ASN barkodu doğru", "D1'deki barkod N + ASN no döndürüyor (N10867530)"],
           ["☐", "Tüm başlıklar var", "SUPP (V), TO, CUST, PART (P), STR LOC 1, QTY (Q), DELIVERY DOC/ASN NUMBER (N), DATE, CONTAINER, GROSS WGT, SERIAL NO (S), DOCK CODE"],
           ["☐", "Miktar ve ağırlık", "Miktarda baştaki sıfır yok; ağırlık tam sayı ve birimi yanında (130 KG)"],
           ["☐", "Fabrika adı FORD ile başlıyor", "TO altında FORD …"],
           ["☐", "Türkçe karakter ve % / $ + yok", "Etiketin hiçbir yerinde"],
           ["☐", "Boyut ve ölçek", "Basılan etiket 203 × 148 mm; QR ≈ 65 mm; seri barkodu ≥ 9 mm yüksek"]]
    st.append(table(chk, [7 * mm, 55 * mm, W - 62 * mm], styles=[("ALIGN", (0, 0), (0, -1), "CENTER")]))
    st.append(Spacer(1, 6))
    st.append(P("Sık yapılan hatalar", "h2"))
    st.append(table([["Yanlış", "Doğru", "Neden"],
                     ["Master etiketinde <font name='Courier'>S945654145</font>", "<font name='Courier'>M945654145</font>", "Seri DI etiket tipine uymalı"],
                     ["QR'da hem <font name='Courier'>M…</font> hem <font name='Courier'>5S…</font>", "Sadece <font name='Courier'>M…</font>", "Tek seri DI"],
                     ["Mixed-Master'da <font name='Courier'>PS1TB S11779 AA</font>, <font name='Courier'>Q130</font>",
                      "<font name='Courier'>P&lt;GS&gt;Q&lt;GS&gt;</font> (değersiz), blok boş", "Mixed-Master tüm karışık yükü temsil eder"],
                     ["Mixed-Master seri barkodu <font name='Courier'>945654147</font>", "<font name='Courier'>M945654147</font>", "Mixed-Master'da DI barkodun başında"],
                     ["Dock yok diye <font name='Courier'>1L</font> kaydını silmek", "<font name='Courier'>…&lt;GS&gt;1L&lt;GS&gt;…</font> (boş değer)", "Ford şablonu: DI yerinde kalır"],
                     ["<font name='Courier'>Q 65</font> / <font name='Courier'>Q000065</font>", "<font name='Courier'>Q65</font>", "Boşluk ve baştaki sıfır yasak"],
                     ["<font name='Courier'>D27082026</font>", "<font name='Courier'>D260827</font>", "QR tarihi YYAAGG"],
                     ["QR'a '&lt;GS&gt;' yazısı", "ASCII 29 karakteri", "Okuyucu ayraç olarak sadece kontrol karakterini tanır"],
                     ["Seri barkodunda <font name='Courier'>S945654145</font>", "<font name='Courier'>945654145</font>", "Sertifikasyon kontrolü (Technical Checks 5)"],
                     ["14.7 KG", "15 KG", "Ağırlık tam sayı; 1'in altı 1'e yuvarlanır"],
                     ["D1'de LINE FEED LOC 2", "DELIVERY DOC/ASN NUMBER (N) + barkod", "Avrupa'da D1 = ASN"],
                     ["Ekran görüntüsü / 150 dpi resim göndermek", "PDF (resimse ≥ 300 dpi)", "Düşük çözünürlükte barkod okunamaz"]],
                    [58 * mm, 58 * mm, W - 116 * mm]))

    # ---------------------------------------------------- adım 10
    st += step(10, "Ford'a sertifikasyon için gönderin", "Onay alınca sertifikalı etiketle sevkiyata başlayabilirsiniz")
    st += bullets(["Kullandığınız <b>her etiket tipinden bir örnek</b> hazırlayın (Container, Master, gerekiyorsa Mixed-Master). Sipariş yoksa örnek veri kullanılabilir; "
                   "sertifikasyondan sonra etiketlere gerçek sevkiyat verisi basılır.",
                   "Her etiketi <b>ayrı bir dosya</b> olarak, tercihen <b>PDF</b> kaydedin (resim ise en az 300 dpi). Birden çok etiketi tek dosyada birleştirmeyin.",
                   "Dosyaları şu şekilde adlandırın (AB12C yerine kendi tedarikçi kodunuz):"])
    st.append(table([["Etiket", "Dosya adı"], ["Container", "<font name='Courier'>AB12C_Container.pdf</font>"],
                     ["Master", "<font name='Courier'>AB12C_Master.pdf</font>"], ["Mixed-Master", "<font name='Courier'>AB12C_MixedMaster.pdf</font>"]],
                    [40 * mm, W - 40 * mm]))
    st.append(Spacer(1, 6))
    st += bullets(["Dosyaları <b>MGTL@ford.com</b> adresine gönderin. Sorularınızı <b>ayrı bir e-postayla</b> iletin; soru ve ekler aynı e-postada olursa inceleme gecikir.",
                   "Düzeltme istenirse hata raporundaki maddeleri düzeltip <b>3 iş günü içinde</b> yeniden gönderin (ek süre gerekiyorsa aynı süre içinde bildirin).",
                   "Onay e-postası geldiğinde, e-postadaki ek ambalaj kurallarını kabul ettiğinizi yanıtlayarak bildirin.",
                   "Ford'un bildirdiği son tarihlere uyun (küresel tedarikçiler için: etiket gönderimi 9 Ekim 2026, sertifikalı etiketle sevkiyat 2027 1. çeyrek).",
                   "Sertifikasyon öncesi basılmış stoktaki etiketlerin değiştirilmesi gerekmez; sertifikasyondan sonra üretilen tüm mal yeni etiketle gönderilir.",
                   "Genel sorular: <b>SCHelp@ford.com</b>"])

    # ---------------------------------------------------- ek: örnek etiketler
    st.append(PageBreak())
    st.append(P("Ek – Örnek etiketler (Avrupa, 6×8 / A5)", "h1"))
    st.append(P("Aşağıdaki örnekler Ford GTL denetim kurallarına göre kontrol edilmiştir. Kendi etiketinizi bunlarla yan yana karşılaştırabilirsiniz.", "sub"))
    for lt, title in (("CONTAINER", "Container etiketi (seri DI: S)"), ("MASTER", "Master etiketi (seri DI: M, G1'de MASTER)"),
                      ("MIXED", "Mixed etiketi – karışık yükteki kutu (seri DI: 5S, G1'de MIXED)"),
                      ("MIXED-MASTER", "Mixed-Master etiketi – karışık yükün tamamı (seri DI: M, G1'de MIXED MASTER; "
                                       "parça no / miktar yok, seri barkodu M945654147)")):
        n = EX[lt]
        block = [P(title, "h2"), img(label_png(n), W * 0.86), Spacer(1, 3),
                 Paragraph("QR: " + escape(readable(n["_payload"])), S["mono"]), Spacer(1, 10)]
        st.append(KeepTogether(block))
    return st


def main():
    doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=17 * mm,
                            title="Ford GTL Etiketi – ERP Kurulum Rehberi (Avrupa)", author="Ford GTL Label Manager",
                            subject="BAO-1122-L 2026 tedarikçi ERP kurulum rehberi")
    doc.build(build(), onFirstPage=cover, canvasmaker=Canvas)
    # 2. geçiş: adımların gerçek sayfa numaralarını bulup içindekiler tablosuna yaz
    import pymupdf
    pdf = pymupdf.open(OUT)
    pages = {}
    for i, t in enumerate(STEP_TITLES, start=1):
        for p in range(1, pdf.page_count):
            if t in pdf[p].get_text():
                pages[i] = p + 1
                break
    pdf.close()
    doc.build(build(pages), onFirstPage=cover, canvasmaker=Canvas)
    print(OUT, pages)


if __name__ == "__main__":
    main()
