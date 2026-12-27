"""GTL Etiket – çekirdek: şartname, doğrulama, QR verisi, etiket çizimi (PDF ve önizleme)."""
from __future__ import annotations

import datetime as _dt
import io
import math
import os
import re
from dataclasses import dataclass, field

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from . import code128

RS, GS, EOT = "\x1e", "\x1d", "\x04"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
FORBIDDEN = re.compile(r"[%/$+]")
LABEL_TYPES = ["CONTAINER", "MASTER", "MIXED", "MIXED-MASTER", "ILVS-MIXED-MASTER"]
SERIAL_DIS = ["S", "3S", "4S", "5S", "M", "G"]
# GTL Technical Checks (2026): etiket tipine göre izin verilen seri DI'ları (ilk değer varsayılan)
SERIAL_DI_BY_TYPE = {"CONTAINER": ["S", "3S"], "MASTER": ["M", "4S"], "MIXED": ["5S"], "MIXED-MASTER": ["M", "4S"], "ILVS-MIXED-MASTER": ["G"]}
DEFAULT_DI = {t: v[0] for t, v in SERIAL_DI_BY_TYPE.items()}
# Lisans plakası DI'ı: 1J en alt birim, 6J master (benzer parça), 5J mixed (farklı parça)
LICENSE_DI_BY_TYPE = {"CONTAINER": "1J", "MASTER": "6J", "MIXED": "5J", "MIXED-MASTER": "5J", "ILVS-MIXED-MASTER": "5J"}
# Parça no / açıklama / miktar TAŞIMAYAN etiket tipleri: Mixed-Master karışık yükün tamamını temsil eder;
# parça no ve miktar Mixed (5S) kutu etiketlerinde yer alır (Ford GTL sertifikasyon geri bildirimi, 2026-10-07).
# QR'da P ve Q DI'ları boş değerle kalır; 1D seri barkodu DI ile başlar (BAO §4.2).
NO_PART_TYPES = {"MIXED-MASTER", "ILVS-MIXED-MASTER"}
# Parça no / açıklama / miktarı İSTEĞE BAĞLI tipler (boşsa QR'da P/Q DI'ları boş değerle kalır, uyarı verilir)
OPTIONAL_PART_TYPES = {"MIXED"}
# Bölgeler: D1 bloğu Avrupa & Güney Amerika'da ASN (N + Code 128), diğerlerinde Line Feed Loc 2 (20L)
REGIONS = {
    "EU": ("Avrupa", "N", "6x8"),
    "SA": ("Güney Amerika", "N", "4x6"),
    "NA": ("Kuzey Amerika / Asya-Pasifik / Afrika", "20L", "4x6"),
}
LABEL_SIZES = {"6x8": (203.2, 148.08, 74.04), "4x6": (152.4, 101.6, 50.8)}
LABEL_TYPE_FILE = {"CONTAINER": "Container", "MASTER": "Master", "MIXED": "Mixed", "MIXED-MASTER": "MixedMaster", "ILVS-MIXED-MASTER": "ILVSMixedMaster"}

# (kod, başlık, başlık rengi, hücre rengi)
GROUPS = [
    ("SUP", "Supplier", "#9DC3E6", "#EEF5FC"),
    ("CUS", "Customer", "#A9D18E", "#F1F8EC"),
    ("PRT", "Part", "#FFD966", "#FFF9E3"),
    ("LBL", "Label", "#B4A7D6", "#F3F0FA"),
    ("PRD", "Production", "#F4B183", "#FDF0E7"),
    ("OTH", "Other", "#D0D0D0", "#FFFFFF"),
]
GROUP_TITLE = {g[0]: g[1] for g in GROUPS}
GROUP_BY_CODE = {g[0]: g for g in GROUPS}

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")


@dataclass
class Field:
    key: str
    header: str
    block: str
    mandatory: bool
    colReq: bool
    di: str
    maxLen: int
    ftype: str
    lpb: str
    font: str
    height: str
    desc: str
    group: str = "LBL"
    choices: list = field(default_factory=list)
    default: object = ""
    aliases: list = field(default_factory=list)
    combo: bool = False


def F(key, header, block, mandatory, colReq, di, maxLen, ftype, lpb, font, height, desc, **o):
    return Field(key, header, block, mandatory, colReq, di, maxLen, ftype, lpb, font, height, desc,
                 group=o.get("group", "LBL"), choices=list(o.get("choices", [])), default=o.get("default", ""),
                 aliases=list(o.get("aliases", [])), combo=bool(o.get("combo", False)))


# Birim (UoM) yalnız bu listeden seçilir
UOMS = ["EA", "PC", "KG", "GM", "LT", "ML", "MT", "MM", "BX", "PK", "PL"]
UOM_DESC = {"EA": "Each", "PC": "Piece", "KG": "Kilogram", "GM": "Gram", "LT": "Litre", "ML": "Mililitre", "MT": "Metre", "MM": "Milimetre",
            "BX": "Box", "PK": "Pack", "PL": "Pallet"}
UOM_HELP = ", ".join("%s %s" % (u, UOM_DESC[u]) for u in UOMS)

FIELDS = [
    F("supplier", "Supplier GSDB", "A1", True, True, "V", 5, "A/N", "2", "32-36", "0.483", "Ford GSDB tedarikçi kodu (5 karakter). Seçince Supplier Name gelir", group="SUP", combo=True, aliases=["supplier code"]),
    F("supplier_name", "Supplier Name", "A1", True, True, "", 35, "A/N", "8", "6-7", "0.106", "Tedarikçi adı, tek satır (maks 35)", group="SUP", combo=True, aliases=["supplier name v"]),
    F("cust_code", "Cust GSDB", "A2", True, True, "8V", 5, "A/N", "4", "12-16", "0.212", "Ford müşteri GSDB kodu (5). Seçince Customer Name gelir", group="CUS", combo=True, aliases=["cust code", "customer code", "customer gsdb"]),
    F("customer", "Customer Name", "A2", True, True, "", 30, "A/N", "8", "6-7", "0.106", "Müşteri fabrika adı, FORD ile başlamalı (maks 30)", group="CUS", combo=True, aliases=["customer"]),
    F("part", "Part No", "B1", True, True, "P", 30, "A/N", "1-1.5", "40-48", "0.675", "Ford parça no (PREFIX-BASE-SUFFIX). Seçince parça bilgileri gelir", group="PRT", combo=True, aliases=["part number"]),
    F("description", "Part Desc [Ford]", "B1", True, True, "", 36, "A/N", "7", "10-12", "0.182", "Parça açıklaması (maks 36)", group="PRT", aliases=["desc", "part desc", "part description"]),
    F("quantity", "Quantity", "C2", True, True, "Q", 6, "N", "2", "34-38", "0.483", "Miktar (sadece sayı, maks 6)", group="PRT", aliases=["qty"]),
    F("uom", "UoM", "C2", False, False, "", 3, "LIST", "4", "16-18", "", "Birim (EA/PC ise gerekmez), barkodlanmaz: " + UOM_HELP, group="PRT", choices=UOMS),
    F("container", "Container", "E1", True, True, "B", 15, "A/N", "5", "10-14", "0.182", "Ambalaj BASE-SUFFIX (base ≤9, Avrupa'da ≤8; suffix ≤5)", group="PRT", combo=True),
    F("gross_weight", "Gross Weight", "E1", True, True, "Z", 10, "N", "4", "12-16", "0.212", "Brüt ağırlık, tam sayı", group="PRT", combo=True),
    F("weight_unit", "Weight Unit", "E1", False, False, "", 2, "LIST", "", "", "", "KG veya LB", group="PRT", choices=["KG", "LB"], default="KG"),
    F("dock_code", "Dock Code", "F2", False, True, "1L", 2, "A/N", "1-1.5", "46-50", "0.729", "Dock code (maks 2)", group="PRT", combo=True),
    F("storage_loc", "Storage Loc", "C1", False, True, "L", 10, "A/N", "3", "20-24", "0.303", "Storage location (maks 10)", group="PRT", combo=True),
    F("line_feed", "Line Feed Loc 2", "D1", False, False, "20L", 10, "A/N", "3", "18-22", "0.303", "Line Feed Location 2 (maks 10). K.Amerika/Asya/Afrika'da D1'de basılır; EDI'de yoksa boş", group="PRT", combo=True, aliases=["line feed", "line feed loc", "line feed loc 2", "linefeed", "20l"]),
    F("sup_part", "Supplier Part No", "A2", False, False, "1P", 20, "A/N", "8", "8-10", "0.12", "Tedarikçi parça no (opsiyonel)", group="PRT", aliases=["sup part #", "sup part", "supplier part"]),
    F("delivery_doc", "ASN Numarası", "D1", False, True, "N", 8, "A/N", "3", "18-22", "0.271", "Delivery Doc / ASN no (maks 8). Avrupa & Güney Amerika'da D1'de Code 128 barkodlu basılır", group="LBL", aliases=["asn", "asn no", "asn number", "delivery doc", "delivery doc/asn", "asn numarasi"]),
    F("label_type", "Label Type", "G1", True, True, "", 17, "LIST", "3", "18-22", "0.303", "CONTAINER (S/3S), MASTER (M/4S), MIXED (5S, karışık yükteki kutu), MIXED-MASTER (M/4S, karışık yükün tamamı – parça no/miktar yok), ILVS-MIXED-MASTER (G, yalnız K.Amerika)", group="LBL", choices=LABEL_TYPES, default="CONTAINER"),
    F("label_date", "Label Date", "E1", True, True, "D", 9, "D", "4", "12-16", "0.212", "DDMMMYYYY (boşsa bugün)", group="LBL"),
    F("copies", "Label Count", "", False, False, "", 4, "INT", "", "", "", "Bu satırdan basılacak etiket adedi", group="LBL", default="1", aliases=["label copies", "copies", "adet"]),
    F("half_size", "Kutu Etiketi", "", False, True, "", 0, "BOOL", "", "", "", "TRUE = kutu etiketi (A4'e 4), FALSE = normal etiket (A4'e 2)", group="LBL", default="FALSE", aliases=["half size", "halfsize", "half", "kutu"]),
    F("lot", "Lot/Batch", "G1", False, False, "1T", 13, "A/N", "7", "8-10", "0.138", "Lot / parti no", group="PRD", aliases=["lot", "batch"]),
    F("exp_date", "Exp Date", "F2", False, False, "15D", 9, "D", "5", "12-16", "0.212", "Son kullanma tarihi DDMMMYYYY (raf ömürlü parçalar)", group="PRD", aliases=["date", "expiration date"]),
    F("cash_date", "CASH Date", "F2", False, False, "14D", 9, "D", "5", "12-16", "0.212", "CASH (sürekli tavlama / ısıl işlem) tarihi DDMMMYYYY", group="PRD", aliases=["cash", "cash date", "14d"]),
    F("shift", "Shift", "G1", False, False, "", 1, "A/N", "7", "8-10", "0.138", "Vardiya (1 karakter)", group="PRD"),
    F("work_center", "W/C", "G1", False, False, "", 5, "A/N", "7", "8-10", "0.138", "İş merkezi (maks 5)", group="PRD", aliases=["work center"]),
    F("control_item", "Control Item", "B1", False, False, "", 0, "BOOL", "", "", "0.472", "TRUE ise ters delta basılır", group="OTH", default="FALSE"),
    F("part_control", "Part Control Number", "C1", False, False, "", 3, "A/N", "3", "14-18", "0.254", "2 (Avrupa) veya 3 karakter", group="OTH"),
    F("finis", "Finis / Prototype", "C2", False, False, "", 7, "A/N", "8", "6-10", "0.12", "FCSD Finis / prototip no", group="OTH", aliases=["finis"]),
    F("gpirs", "GPIRS", "C2", False, False, "", 10, "A/N", "8", "6-10", "0.12", "GPIRS sipariş no – sadece okunur yazı, barkodlanmaz", group="OTH", aliases=["gpirs no", "gpirs number"]),
    F("license_plate", "License Plate", "", False, False, "J", 22, "A/N", "", "", "", "Opsiyonel lisans plakası (sadece QR): CONTAINER 1J, MASTER 6J, MIXED 5J; büyük harf/rakam, maks 22", group="OTH", aliases=["license plate", "lisans plakasi", "1j", "5j", "6j"]),
    F("make_origin", "Make Origin", "A2", False, False, "", 20, "A/N", "8", "8-10", "0.12", "Menşei ülke", group="OTH", aliases=["made in"]),
    F("eng_alert", "Eng. Alert", "A2", False, False, "", 9, "A/N", "7", "8-10", "0.138", "Mühendislik uyarısı", group="OTH", aliases=["eng alert"]),
    F("serial_di", "Serial DI", "F2", False, False, "", 2, "LIST", "9", "6-8", "0.106", "Boşsa etiket tipine göre", group="OTH", choices=SERIAL_DIS),
    F("serial", "Serial Number", "F2", False, True, "", 9, "A/N", "2", "26-30", "0.426", "Boşsa otomatik benzersiz numara", group="OTH"),
]
FBK = {f.key: f for f in FIELDS}
MASTER = {
    "SUP": {"keys": ["supplier", "supplier_name"], "title": "Supplier"},
    "CUS": {"keys": ["cust_code", "customer"], "title": "Customer"},
    "PRT": {"keys": ["part", "description", "quantity", "uom", "container", "gross_weight", "weight_unit", "dock_code", "storage_loc", "line_feed", "sup_part"], "title": "Part"},
}
# Tedarikçi – müşteri – parça eşleştirmesi (store.links); etiket formundaki listeler buna göre daralır
LINK_KEYS = ["supplier", "cust_code", "part"]
KEY_GROUP = {"supplier": "SUP", "cust_code": "CUS", "part": "PRT"}
NAME_GROUP = {"supplier_name": "SUP", "customer": "CUS"}
FIELD_GROUP = {k: g for g, m in MASTER.items() for k in m["keys"]}


def norm_header(h) -> str:
    return re.sub(r"[\s*.()_]+", " ", "" if h is None else str(h)).strip().lower()


HEADER_LOOKUP: dict[str, str] = {}
for _f in FIELDS:
    HEADER_LOOKUP[norm_header(_f.header)] = _f.key
    HEADER_LOOKUP[norm_header(_f.key)] = _f.key
    for _a in _f.aliases:
        HEADER_LOOKUP.setdefault(norm_header(_a), _f.key)


# ---------------------------------------------------------------- yardımcılar
def today() -> _dt.date:
    return _dt.date.today()


def pad(n, w=2) -> str:
    return str(n).rjust(w, "0")


def fmt_hr(d: _dt.date) -> str:
    return pad(d.day) + MONTHS[d.month - 1] + str(d.year)


def fmt_bc(d: _dt.date) -> str:
    return pad(d.year % 100) + pad(d.month) + pad(d.day)


def _mk_date(y, m, d) -> _dt.date:
    if y < 100:
        y += 2000
    return _dt.date(y, m, d)  # geçersizse ValueError


def parse_date(v) -> _dt.date:
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 20000 < v < 80000:
        return _dt.date(1899, 12, 30) + _dt.timedelta(days=int(math.floor(v)))
    s = str(v).strip().upper()
    try:
        m = re.match(r"^(\d{1,2})\s*([A-Z]{3})\s*(\d{4})$", s)
        if m and m.group(2) in MONTHS:
            return _mk_date(int(m.group(3)), MONTHS.index(m.group(2)) + 1, int(m.group(1)))
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if m:
            return _mk_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", s)
        if m:
            return _mk_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
        if m:
            return _mk_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2})$", s)
        if m:
            return _mk_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        pass
    raise ValueError("Tarih anlaşılamadı (DDMMMYYYY örn. 25DEC2025)")


def to_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, _dt.datetime):
        return fmt_hr(v.date())
    if isinstance(v, _dt.date):
        return fmt_hr(v)
    if isinstance(v, float):
        if math.isfinite(v) and v.is_integer():
            return str(int(v))
        return repr(v)
    return str(v)


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


TRUE_SET = {"TRUE", "1", "YES", "Y", "X", "EVET", "E", "DOĞRU", "DOGRU", "T", "VAR"}
FALSE_SET = {"FALSE", "0", "NO", "N", "HAYIR", "H", "YANLIŞ", "YANLIS", "F", "", "YOK"}


def parse_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    s = tr_upper(str("" if v is None else v).strip())
    s2 = s.replace("İ", "I")
    if s in TRUE_SET or s2 in TRUE_SET:
        return True
    if s in FALSE_SET or s2 in FALSE_SET:
        return False
    raise ValueError("TRUE / FALSE olmalı")


def parse_bool_safe(v) -> bool:
    try:
        return parse_bool(v)
    except ValueError:
        return False


def split_segs(s) -> list[str]:
    return [x for x in re.split(r"[\s-]+", str(s or "")) if x]


def _is_blank(v) -> bool:
    return v is None or str(v).strip() == ""


def _leading_float(s: str):
    m = re.match(r"^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", s)
    return float(m.group(0)) if m else None


# ---------------------------------------------------------------- doğrulama
def norm_label_type(v) -> str:
    s = re.sub(r"\s+", " ", to_text(v).strip().upper()).replace(" LABEL", "", 1)
    return re.sub(r"[ _]", "-", s)


def region_d1(region: str) -> str:
    """Bölgenin D1 bloğunda kullandığı DI: 'N' (ASN) veya '20L' (Line Feed Loc 2)."""
    return REGIONS.get(region, REGIONS["EU"])[1]


def validate_row(raw: dict, region: str = "EU"):
    """Bir satırı şartnameye göre doğrular. (norm, err, warn) döner."""
    norm, err, warn = {}, {}, {}
    lt_pre = norm_label_type(raw.get("label_type")) or "CONTAINER"
    nopart = lt_pre in NO_PART_TYPES
    optpart = lt_pre in OPTIONAL_PART_TYPES

    def text_of(k):
        s = to_text(raw.get(k)).strip()
        if any(ord(ch) > 126 or ord(ch) < 32 for ch in s):
            err[k] = "Sadece İngilizce/ASCII karakter kullanılabilir (Ş, Ğ, Ü, İ, Ö, Ç olmaz)"
        return re.sub(r"\s+", " ", s).upper()

    for f in FIELDS:
        k = f.key
        if f.ftype == "BOOL":
            v = raw.get(k)
            try:
                norm[k] = parse_bool(f.default if v is None else v)
            except ValueError as e:
                err[k] = str(e)
                norm[k] = False
            continue
        if f.ftype == "D":
            v = raw.get(k)
            if _is_blank(v):
                norm[k] = today() if k == "label_date" else None
                continue
            try:
                norm[k] = parse_date(v)
            except ValueError as e:
                err[k] = str(e)
                norm[k] = None
            continue
        s = text_of(k)
        if k in err:
            norm[k] = s
            continue
        if f.ftype == "INT":
            s = s or f.default
            x = _leading_float(s)
            n = int(x) if x is not None and math.isfinite(x) else None
            if n is None or not (1 <= n <= 999):
                err[k] = "1-999 arası tam sayı olmalı"
                norm[k] = 1
            else:
                norm[k] = n
            continue
        if f.ftype == "LIST":
            if k == "label_type":
                s = norm_label_type(s) or f.default
            if k == "weight_unit":
                s = {"KGS": "KG", "LBS": "LB"}.get(s) or s or f.default
            if s and s not in f.choices:
                err[k] = "Geçerli değerler: " + ", ".join(f.choices)
            norm[k] = s
            continue
        if f.ftype == "N" and s:
            s2 = s.replace(",", ".", 1).replace(" ", "")
            if k == "gross_weight":
                try:
                    val = float(s2) if s2 else None
                except ValueError:
                    val = None
                if val is None or not math.isfinite(val) or val < 0:
                    err[k] = "Sayısal olmalı (tam sayı)"
                else:
                    n = int(math.floor(val + 0.5))
                    if n < 1:
                        n = 1
                    if val != n:
                        warn[k] = "Tam sayıya yuvarlandı: %d" % n
                    s = str(n)
            elif not re.match(r"^\d+(\.0+)?$", s2):
                err[k] = "Sadece tam sayı olmalı"
            else:
                s = str(int(s2.split(".")[0]))
                if s == "0":
                    err[k] = "0 olamaz"
        if s and FORBIDDEN.search(s):
            err[k] = "% / $ + karakterleri kullanılamaz (şartname 6.2)"
        if f.mandatory and not s and k not in err and not ((nopart or optpart) and k in ("part", "description", "quantity")):
            err[k] = "Zorunlu alan (şartnamede 'X')"
        norm[k] = s

    if norm.get("supplier") and "supplier" not in err and not re.match(r"^[A-Z0-9]{5}$", norm["supplier"]):
        err["supplier"] = "GSDB kodu 5 alfanümerik karakter olmalı"
    if norm.get("cust_code") and "cust_code" not in err and not re.match(r"^[A-Z0-9]{5}$", norm["cust_code"]):
        err["cust_code"] = "Müşteri GSDB kodu 5 alfanümerik karakter olmalı"
    if norm.get("customer") and "customer" not in err and not norm["customer"].startswith("FORD"):
        err["customer"] = "Müşteri adı 'FORD' ile başlamalı (5.2.2)"
    segs = [] if "part" in err else split_segs(norm.get("part"))
    norm["_segs"] = segs
    norm["part"] = "-".join(segs) if segs else (norm.get("part") or "")
    norm["_part_bc"] = " ".join(segs)
    cs = [] if "container" in err else split_segs(norm.get("container"))
    if "container" not in err and cs:
        if len(cs) > 2:
            err["container"] = "Sadece BASE-SUFFIX (tek tire) olmalı"
        else:
            base_max = 8 if region == "EU" else 9  # BAO-1122-L 5.7.2: base en fazla 9, Avrupa'da 8
            if len(cs[0]) > base_max:
                err["container"] = "Container base en fazla %d karakter%s" % (base_max, " (Avrupa)" if region == "EU" else "")
            if len(cs) == 2 and len(cs[1]) > 5:
                err["container"] = "Container suffix en fazla 5 karakter"
        norm["container"] = "-".join(cs)
    norm["_cont_bc"] = " ".join(cs)
    for f in FIELDS:
        if f.ftype in ("A/N", "N") and f.maxLen and f.key not in err:
            v = norm.get(f.key) or ""
            if len(v) > f.maxLen:
                err[f.key] = "En fazla %d karakter (şu an %d)" % (f.maxLen, len(v))
    if norm.get("part_control") and "part_control" not in err and len(norm["part_control"]) not in (2, 3):
        err["part_control"] = "2 (Avrupa) veya 3 (K.Amerika) karakter olmalı"
    if norm.get("serial") and "serial" not in err:
        if not re.match(r"^[A-Z0-9]+$", norm["serial"]):
            err["serial"] = "Seri no sadece harf ve rakam içermeli"
        elif norm.get("copies", 1) > 1:
            err["serial"] = "Label Count > 1 ise seri no boş bırakılmalı (otomatik verilir)"
    lt = norm.get("label_type") or "CONTAINER"
    if not norm.get("serial_di") and lt in DEFAULT_DI:
        norm["serial_di"] = DEFAULT_DI[lt]
    di = norm.get("serial_di")
    if "serial_di" not in err and "label_type" not in err and lt in SERIAL_DI_BY_TYPE and di not in SERIAL_DI_BY_TYPE[lt]:
        err["serial_di"] = "%s etiketinde seri DI %s olmalı (GTL Technical Checks 2)" % (lt, " / ".join(SERIAL_DI_BY_TYPE[lt]))
    if lt == "ILVS-MIXED-MASTER" and region != "NA" and "label_type" not in err:
        warn["label_type"] = "ILVS Mixed-Master (G) sadece Kuzey Amerika sevkiyatlarında kullanılır"
    if nopart:
        for k in ("part", "description", "quantity"):
            if norm.get(k) and k not in err:
                err[k] = ("Mixed-Master etiketi karışık yükün tamamını temsil eder: parça no / açıklama / miktar olmamalı, boş bırakın "
                          "(parça ve miktar Mixed (5S) kutu etiketlerinde yer alır – Ford GTL geri bildirimi)")
    if optpart and not err:
        for k in ("part", "quantity"):
            if not norm.get(k):
                warn.setdefault(k, "Karışık yük etiketi: boş bırakıldı, QR'da DI boş değerle yer alır")
    if norm.get("license_plate") and "license_plate" not in err and not re.match(r"^[A-Z0-9]+$", norm["license_plate"]):
        err["license_plate"] = "Lisans plakası sadece büyük harf ve rakam içermeli (maks 22)"
    if region_d1(region) == "N":
        if not norm.get("delivery_doc") and "delivery_doc" not in err:
            warn["delivery_doc"] = "%s sevkiyatında D1'e ASN numarası (N) ve barkodu basılmalı – şu an boş" % REGIONS[region][0]
    elif norm.get("delivery_doc") and not norm.get("line_feed") and "delivery_doc" not in err:
        warn["line_feed"] = "Bu bölgede D1'de Line Feed Loc 2 basılır; ASN yalnızca QR'a yazılır"
    if norm.get("shift") and "shift" not in err and len(norm["shift"]) != 1:
        err["shift"] = "1 karakter olmalı"
    if norm.get("label_date"):
        norm["_date_hr"] = fmt_hr(norm["label_date"])
        norm["_date_bc"] = fmt_bc(norm["label_date"])
    if norm.get("exp_date"):
        norm["_exp_hr"] = fmt_hr(norm["exp_date"])
        norm["_exp_bc"] = fmt_bc(norm["exp_date"])
    if norm.get("cash_date"):
        norm["_cash_hr"] = fmt_hr(norm["cash_date"])
        norm["_cash_bc"] = fmt_bc(norm["cash_date"])
        if norm.get("exp_date"):
            warn.setdefault("cash_date", "Exp ve CASH tarihi birlikte: F2'de Exp basılır, CASH yalnızca QR'a yazılır")
    norm["_region"] = region if region in REGIONS else "EU"
    return norm, err, warn


def norm_to_cell(k, norm):
    f, v = FBK[k], norm.get(k)
    if f.ftype == "BOOL":
        return bool(v)
    if f.ftype == "D":
        return fmt_hr(v) if v else ""
    return "" if v is None else str(v)


def qr_elements(n: dict):
    """Ford QR veri şablonu (GTL Technical Checks 1): zorunlu DI'lar değer boş olsa da yerinde kalır,
    opsiyonel DI'lar yalnızca değer varsa eklenir. Tam olarak bir seri DI bulunur."""
    v = lambda k: "" if n.get(k) is None else str(n.get(k))
    d1 = region_d1(n.get("_region") or "EU")
    els = [("P", v("_part_bc")), ("Q", v("quantity")), ("V", v("supplier")), ("D", v("_date_bc")), ("8V", v("cust_code")),
           ("B", v("_cont_bc")), ("Z", v("gross_weight")), ("L", v("storage_loc")), ("1L", v("dock_code"))]
    if d1 == "N":
        els.append(("N", v("delivery_doc")))
        if v("line_feed"):
            els.append(("20L", v("line_feed")))
    else:
        els.append(("20L", v("line_feed")))
        if v("delivery_doc"):
            els.append(("N", v("delivery_doc")))
    els.append((n.get("serial_di") or "S", v("serial")))
    for di, k in (("1P", "sup_part"), ("1T", "lot"), ("14D", "_cash_bc"), ("15D", "_exp_bc")):
        if v(k):
            els.append((di, v(k)))
    if v("license_plate"):
        els.append((LICENSE_DI_BY_TYPE.get(n.get("label_type") or "CONTAINER", "1J"), v("license_plate")))
    return els


def qr_payload(n: dict) -> str:
    return "[)>" + RS + "06" + GS + GS.join(di + val for di, val in qr_elements(n)) + RS + EOT


def serial_barcode_data(n: dict, with_di: bool = False) -> str:
    """1D seri no barkodu: GTL Technical Checks 5'e göre DI'sız seri no. Mixed-Master (M/4S) ve ILVS (G) etiketlerinde
    DI barkodun başında yer alır (BAO §4.2, Ford GTL geri bildirimi); okunur satırda DI basılmaz."""
    di, s = n.get("serial_di") or "S", n.get("serial") or ""
    if not s:
        return ""
    return di + s if (with_di or di == "G" or n.get("label_type") in NO_PART_TYPES) else s


def readable(p) -> str:
    return str(p).replace("\x1e", "<RS>").replace("\x1d", "<GS>").replace("\x04", "<EOT>")


def normalize_master(g, raw: dict):
    keys = MASTER[g]["keys"]
    norm, err, _ = validate_row(raw, "NA")  # anaveri bölgeden bağımsız: en geniş sınırla doğrulanır (Avrupa sınırı etiket satırında)
    e2 = {k: m for k, m in err.items() if k in keys and not _is_blank(raw.get(k))}
    if _is_blank(raw.get(keys[0])):
        e2[keys[0]] = "Anahtar alan boş olamaz"
    data = {k: (norm_to_cell(k, norm) if not _is_blank(raw.get(k)) else "") for k in keys}
    return data, e2


# ---------------------------------------------------------------- yazı tipleri
CAP = 0.718
FONTS = {"regular": "Helvetica", "bold": "Helvetica-Bold", "narrow": None}
_fonts_ready = False


def setup_fonts():
    """Dar kalın etiket yazı tipi ve rapor için Liberation Sans'ı kaydeder."""
    global _fonts_ready
    if _fonts_ready:
        return
    _fonts_ready = True
    try:
        pdfmetrics.registerFont(TTFont("GTLNarrow", os.path.join(FONT_DIR, "narrowBold.ttf")))
        FONTS["narrow"] = "GTLNarrow"
    except Exception:
        FONTS["narrow"] = None
    try:
        pdfmetrics.registerFont(TTFont("LS", os.path.join(FONT_DIR, "sans.ttf")))
        pdfmetrics.registerFont(TTFont("LS-Bold", os.path.join(FONT_DIR, "sansBold.ttf")))
        from reportlab.lib.fonts import addMapping
        addMapping("LS", 0, 0, "LS")
        addMapping("LS", 1, 0, "LS-Bold")
        addMapping("LS", 0, 1, "LS")
        addMapping("LS", 1, 1, "LS-Bold")
    except Exception:
        pass


def str_width(s: str, font: str, size: float) -> float:
    """Yazı genişliği (inç)."""
    return pdfmetrics.stringWidth(s, font, size) / 72.0


# ---------------------------------------------------------------- çizim arka ucu (reportlab, inç, sol-üst orijin)
class PdfBackend:
    def __init__(self, c: rl_canvas.Canvas, ox: float, oy: float, page_h: float):
        self.c, self.ox, self.oy, self.ph = c, ox, oy, page_h

    def _p(self, x, y):
        return (self.ox + x) * 72.0, (self.ph - (self.oy + y)) * 72.0

    def line(self, x1, y1, x2, y2, lw):
        c = self.c
        c.setLineWidth(lw)
        c.setStrokeColorRGB(0, 0, 0)
        c.line(*self._p(x1, y1), *self._p(x2, y2))

    def rect_stroke(self, x, y, w, h, lw):
        c = self.c
        c.setLineWidth(lw)
        c.setStrokeColorRGB(0, 0, 0)
        X, Y = self._p(x, y + h)
        c.rect(X, Y, w * 72.0, h * 72.0, stroke=1, fill=0)

    def fill_rect(self, x, y, w, h):
        c = self.c
        c.setFillColorRGB(0, 0, 0)
        X, Y = self._p(x, y + h)
        c.rect(X, Y, w * 72.0, h * 72.0, stroke=0, fill=1)

    def text(self, s, x, y, font, size, hs):
        c = self.c
        X, Y = self._p(x, y)
        c.saveState()
        c.setFillColorRGB(0, 0, 0)
        c.translate(X, Y)
        c.scale(hs, 1)
        c.setFont(font, size)
        c.drawString(0, 0, s)
        c.restoreState()

    def tri(self, pts, lw):
        c = self.c
        c.saveState()
        c.setLineWidth(lw)
        c.setLineJoin(1)
        c.setStrokeColorRGB(0, 0, 0)
        p = c.beginPath()
        p.moveTo(*self._p(*pts[0]))
        p.lineTo(*self._p(*pts[1]))
        p.lineTo(*self._p(*pts[2]))
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.restoreState()

    def grey(self, s, x, y, size):
        c = self.c
        c.saveState()
        c.setFillColorRGB(150 / 255, 150 / 255, 150 / 255)
        c.setFont("Helvetica", size)
        c.drawString(*self._p(x, y), s)
        c.restoreState()

    def dash(self, x1, y1, x2, y2):
        c = self.c
        c.saveState()
        c.setDash(0.05 * 72, 0.04 * 72)
        c.setLineWidth(0.5)
        c.line(*self._p(x1, y1), *self._p(x2, y2))
        c.restoreState()


def pl(pts, v):
    for i in range(len(pts) - 1):
        a0, b0 = pts[i]
        a1, b1 = pts[i + 1]
        if v <= a1 or i == len(pts) - 2:
            return b0 + (v - a0) * (b1 - b0) / (a1 - a0)
    return v


class Painter:
    def __init__(self, be, w, h, opts, xmap=None, ymap=None, fs=1.0):
        self.be, self.w, self.h, self.o, self.fs = be, w, h, opts, fs or 1.0
        self.xmap = xmap or [[0, 0], [w, w]]
        self.ymap = ymap or [[0, 0], [h, h]]
        self.notes: list[str] = []

    def mx(self, x):
        return pl(self.xmap, x)

    def my(self, y):
        return pl(self.ymap, y)

    def box(self, x, y, w, h):
        x0, y0 = self.mx(x), self.my(y)
        return x0, y0, self.mx(x + w) - x0, self.my(y + h) - y0

    def line(self, x1, y1, x2, y2, lw=0.7):
        self.be.line(self.mx(x1), self.my(y1), self.mx(x2), self.my(y2), lw)

    def border(self):
        self.be.rect_stroke(0, 0, self.w, self.h, 0.5)

    def title(self, text, x, y, size=6.5, w=None):
        size = size * min(self.fs, 1.25)
        rx, ry, rw, _ = self.box(x, y, w or 3.0, 0)
        self._text(text, rx, ry, rw, size * CAP / 72, (size, size), "left", False, "top", 0.6, False, True, None)

    def text(self, text, x, y, w, h, pts, align="left", bold=True, valign="center", min_scale=None, slashed=None, fixed=False):
        rx, ry, rw, rh = self.box(x, y, w, h)
        self._text(text, rx, ry, rw, rh, (pts[0] * self.fs, pts[1] * self.fs), align, bold, valign, min_scale, slashed, fixed, pts[0])

    def _text(self, text, x, y, w, h, pts, align, bold, valign, min_scale, slashed, fixed, spec_lo):
        text = "" if text is None else str(text)
        if not text:
            return
        font, narrow = FONTS["regular"], False
        if bold:
            font = FONTS["bold"]
            if FONTS["narrow"]:
                font, narrow = FONTS["narrow"], True
        if min_scale is None:
            min_scale = 0.85 if narrow else 0.70
        if slashed is None:
            slashed = self.o.get("slashed_zero", True) is not False
        lo, hi = pts
        size = hi if fixed else min(hi, h * 72 / CAP)
        floor = max(4, lo * 0.55)
        while True:
            tw = str_width(text, font, size)
            scale = min(1, w / tw) if tw > 0 else 1
            if scale >= min_scale or size <= floor:
                break
            size = max(floor, size - 0.5)
        sl = spec_lo or lo
        if size < sl - 0.01 and not fixed:
            self.notes.append("'%s' punto %.1f (şartname min %s)" % (text, size, sl))
        cap_h = size * CAP / 72
        if valign == "top":
            base = y + cap_h
        elif valign == "bottom":
            base = y + h
        else:
            base = y + (h + cap_h) / 2
        rw = tw * scale
        x0 = x + w - rw if align == "right" else (x + (w - rw) / 2 if align == "center" else x)
        self.be.text(text, x0, base, font, size, scale)
        if slashed and "0" in text:
            zw = str_width("0", font, size) * scale
            lw = max(0.4, size * 0.075)
            for i, ch in enumerate(text):
                if ch == "0":
                    xi = x0 + str_width(text[:i], font, size) * scale
                    self.be.line(xi + zw * 0.27, base - cap_h * 0.12, xi + zw * 0.73, base - cap_h * 0.88, lw)

    def barcode(self, data, x, y, w, h, quiet=0.25):
        if not data:
            return
        rx, ry, rw, rh = self.box(x, y, w, h)
        try:
            bits = code128.encode_bits(data)
        except ValueError:
            self.notes.append("Barkod üretilemedi: %s" % data)
            return
        xd = float(self.o.get("xdim") or 0.015)
        avail = rw - 2 * quiet
        while len(bits) * xd > avail and xd > 0.010 + 1e-9:
            xd = max(0.010, xd - 0.0005)
        if len(bits) * xd > avail + 1e-6:
            self.notes.append("Barkod '%s' alana sığmıyor (X=0.010\")" % data)
        i = 0
        while i < len(bits):
            if bits[i] == "1":
                j = i
                while j < len(bits) and bits[j] == "1":
                    j += 1
                self.be.fill_rect(rx + quiet + i * xd, ry, (j - i) * xd, rh)
                i = j
            else:
                i += 1

    def qr(self, data, x, y, size, version=0, max_in=None):
        """max_in: gerçek (inç) en büyük kenar; etiket büyüse de QR bu ölçüyü geçmez."""
        rx, ry, rw, rh = self.box(x, y, size, size)
        s = min(rw, rh)
        if max_in and s > max_in:
            s = max_in
            ry += min((rh - s) / 2, 0.10)  # üst kenardan en az 4 modül boşluk kalsın
        rx += (rw - s) / 2
        matrix = qr_matrix(data, version)
        n = len(matrix)
        m = s / n
        for r in range(n):
            c = 0
            while c < n:
                if matrix[r][c]:
                    st = c
                    while c < n and matrix[r][c]:
                        c += 1
                    self.be.fill_rect(rx + st * m, ry + r * m, (c - st) * m, m)
                else:
                    c += 1

    def delta(self, x, y, w, h):
        rx, ry, rw, rh = self.box(x, y, w, h)
        s = min(rw, rh / 0.94)
        rx += (rw - s) / 2
        self.be.tri([[rx, ry], [rx + s, ry], [rx + s / 2, ry + s * 0.94]], 2.2 * min(self.fs, 1.3))

    def part_lines(self, segs, x, y, w, h, pts, dw=0):
        if not segs:
            return
        if len(segs) > 3:
            segs = segs[:2] + ["-".join(segs[2:])]
        if len(segs) == 3:
            lh = h / 3
            cap_h = lh * 0.9
            padv = (lh - cap_h) / 2
            self.text(segs[0], x, y + padv, w - dw, cap_h, pts, "left")
            self.text(segs[1], x, y + lh + padv, w, cap_h, pts, "center")
            self.text(segs[2], x, y + 2 * lh + padv, w, cap_h, pts, "right")
        elif len(segs) == 2:
            lh = h / 2
            cap_h = min(lh * 0.8, pts[1] * CAP / 72)
            padv = (lh - cap_h) / 2
            self.text(segs[0], x, y + padv, w - dw, cap_h, pts, "left")
            self.text(segs[1], x, y + lh + padv, w, cap_h, pts, "right")
        else:
            cap_h = min(h * 0.6, pts[1] * CAP / 72)
            self.text(segs[0], x, y + (h - cap_h) / 2, w - dw, cap_h, pts, "center")


def qr_matrix(data: str, version: int = 0):
    """QR modül matrisi (Q hata düzeltme, Byte modu). Sürüm sığmazsa otomatik."""
    import qrcode
    from qrcode.util import QRData, MODE_8BIT_BYTE
    payload = QRData(data.encode("latin-1", errors="replace"), mode=MODE_8BIT_BYTE)
    for v in ([version] if version else []) + [None]:
        q = qrcode.QRCode(version=v, error_correction=qrcode.constants.ERROR_CORRECT_Q, border=0)
        q.add_data(payload)
        try:
            q.make(fit=v is None)
        except Exception:
            continue
        return q.get_matrix()
    raise ValueError("QR üretilemedi")


def _gw(n):
    return ("%s %s" % (n.get("gross_weight") or "", n.get("weight_unit") or "")).strip()


def _lt_lines(n):
    """G1 bloğundaki etiket tipi yazısı (BAO-1122-L 2026 Exhibit 5.2 / 6.2)."""
    return {"MASTER": ["MASTER"], "MIXED": ["MIXED"], "MIXED-MASTER": ["MIXED", "MASTER"],
            "ILVS-MIXED-MASTER": ["MIXED", "MASTER"]}.get(n.get("label_type"), [])


def _serial_bc(p, n):
    return serial_barcode_data(n, bool(p.o.get("serial_bc_di")))


QR_FULL_IN = 73 * 0.035  # BAO 5.11.1: 2.586 × 2.549", modül ≈ 0.035" – 4×6 ve 6×8 etikette aynı gerçek ölçü (sürüm 14 = 73 modül)
FULL_W, FULL_H, HALF_W, HALF_H = 6.0, 4.0, 6.0, 2.0


def draw_full(p: Painter, n: dict):
    L, SPL, yB, yC, yD, yE, yF = 3.19, 1.40, 0.69, 2.29, 2.76, 3.16, 3.55
    p.line(L, 0, L, yF)
    for yy in (yB, yC, yD, yE, yF):
        p.line(0, yy, L, yy)
    p.line(SPL, 0, SPL, yB)
    p.line(SPL, yC, SPL, yD)
    p.title("SUPP (V)", 0.04, 0.04)
    p.text(n.get("supplier_name"), 0.45, 0.03, SPL - 0.48, 0.07, (6, 7))
    p.text(n.get("supplier"), 0.041, 0.19, SPL - 0.08, 0.44, (32, 36))
    x = SPL + 0.04
    p.title("TO", x, 0.04)
    if n.get("eng_alert"):
        p.title("ENG ALERT", 2.08, 0.04)
        p.text(n["eng_alert"], 2.64, 0.025, L - 2.68, 0.10, (8, 10), "right")
    p.text(n.get("customer"), x, 0.135, L - x - 0.04, 0.07, (6, 7))
    p.title("CUST", x, 0.25)
    if n.get("make_origin"):
        p.title("MADE IN", 1.95, 0.25)
        p.text(n["make_origin"], 2.38, 0.24, L - 2.42, 0.085, (8, 10))
    p.text(n.get("cust_code"), x, 0.34, 1.2, 0.16, (12, 16))
    if n.get("sup_part"):
        p.title("SUPP PART (1P)", x, 0.575)
        p.text(n["sup_part"], x + 0.76, 0.56, L - x - 0.80, 0.085, (8, 10))
    p.title("PART (P)", 0.04, yB + 0.04)
    p.text(n.get("description"), 0.50, yB + 0.025, L - 0.54, 0.12, (10, 12))
    dw = 0
    if n.get("control_item"):
        p.delta(L - 0.58, yB + 0.22, 0.50, 0.472)
        dw = 0.62
    p.part_lines(n.get("_segs"), 0.05, yB + 0.20, L - 0.10, yC - yB - 0.22, (40, 48), dw)
    p.title("STR LOC 1", 0.04, yC + 0.035)
    slw = SPL - 0.08
    if n.get("part_control"):
        p.title("CTRL", 1.02, yC + 0.035)
        p.text(n["part_control"], 1.0, yC + 0.12, SPL - 1.03, 0.25, (14, 18), "center")
        slw = 0.92
    p.text(n.get("storage_loc"), 0.04, yC + 0.12, slw, 0.31, (20, 24))
    p.title("QTY (Q)", x, yC + 0.035)
    if n.get("finis") and n.get("gpirs"):
        p.title("FINIS", 1.84, yC + 0.035)
        p.text(n["finis"], 2.10, yC + 0.02, 0.44, 0.09, (6, 10))
        p.title("GPIRS", 2.57, yC + 0.035)
        p.text(n["gpirs"], 2.87, yC + 0.02, L - 2.90, 0.09, (6, 10))
    elif n.get("finis") or n.get("gpirs"):
        t = "FINIS" if n.get("finis") else "GPIRS"
        p.title(t, 2.20, yC + 0.035)
        p.text(n.get("finis") or n.get("gpirs"), 2.46, yC + 0.02, L - 2.50, 0.09, (6, 10))
    qw = L - x - 0.05
    if n.get("uom"):
        qw -= 0.42
        p.text(n["uom"], L - 0.45, yC + 0.25, 0.40, 0.17, (16, 18), "right")
    p.text(n.get("quantity"), x, yC + 0.11, qw, 0.34, (34, 38))
    if region_d1(n.get("_region") or "EU") == "N":
        p.title("DELIVERY DOC/ASN NUMBER (N)", 0.04, yD + 0.03)
        if n.get("delivery_doc"):
            p.text(n["delivery_doc"], 0.04, yD + 0.12, 1.30, 0.26, (18, 22))
            p.barcode("N" + n["delivery_doc"], 1.37, yD + 0.08, L - 1.37, 0.27)
    else:
        p.title("LINE FEED LOC 2", 0.04, yD + 0.03)
        p.text(n.get("line_feed"), 0.04, yD + 0.12, L - 0.10, 0.30, (18, 22))
    p.title("DATE", 0.04, yE + 0.03)
    p.text(n.get("_date_hr"), 0.04, yE + 0.13, 1.05, 0.22, (12, 16))
    p.title("CONTAINER", 1.13, yE + 0.045)
    p.text(n.get("container"), 1.72, yE + 0.02, L - 1.76, 0.165, (10, 14))
    p.title("GROSS WGT", 1.13, yE + 0.245)
    p.text(_gw(n), 1.72, yE + 0.205, L - 1.76, 0.17, (12, 16))
    di = n.get("serial_di") or "S"
    p.barcode(_serial_bc(p, n), 0, yF + 0.05, 2.00, 0.35)
    p.text(n.get("serial"), 2.02, yF + 0.06, 1.93, 0.32, (26, 30), "center")
    p.qr(n["_payload"], 3.33, 0.07, QR_FULL_IN, 14, max_in=QR_FULL_IN)
    gy = 2.80
    if n.get("lot"):
        p.title("LOT/BATCH", 3.23, gy)
        p.text(n["lot"], 3.23, gy + 0.11, 0.76, 0.12, (8, 10))
    if n.get("shift"):
        p.title("SHIFT", 4.02, gy)
        p.text(n["shift"], 4.02, gy + 0.11, 0.40, 0.12, (8, 10))
    if n.get("work_center"):
        p.title("W/C", 4.48, gy)
        p.text(n["work_center"], 4.48, gy + 0.11, 0.48, 0.12, (8, 10))
    lines = _lt_lines(n)
    if len(lines) == 1:  # QR sessiz alanının (4 modül ≈ 0.14") altında kalır
        p.text(lines[0], 4.98, 2.80, FULL_W - 5.03, 0.24, (18, 22), "right")
    elif len(lines) == 2:
        p.text(lines[0], 4.98, 2.80, FULL_W - 5.03, 0.20, (18, 22), "right")
        p.text(lines[1], 4.98, 3.06, FULL_W - 5.03, 0.20, (18, 22), "right")
    p.title("SERIAL NO (%s)" % di, 3.23, 3.43)
    if n.get("_exp_hr") or n.get("_cash_hr"):
        p.title("EXP" if n.get("_exp_hr") else "CASH", 4.55, 3.38)
        p.title("DATE", 4.55, 3.49)
        p.text(n.get("_exp_hr") or n.get("_cash_hr"), 4.05, 3.62, 1.13, 0.17, (12, 16), "center")
    p.title("DOCK CODE", 5.43, 3.36)
    p.text(n.get("dock_code"), 5.22, 3.47, FULL_W - 5.27, 0.48, (46, 50), "right")


def draw_half(p: Painter, n: dict):
    PX, RX, SX, M1, M2, y1, y2, y3, H = 2.27, 4.03, 1.76, 3.16, 3.29, 0.40, 0.89, 1.41, HALF_H
    p.line(PX, 0, PX, H)
    p.line(RX, 0, RX, H)
    p.line(0, y3, RX, y3)
    p.line(PX, y1, RX, y1)
    p.line(PX, y2, RX, y2)
    p.line(M1, 0, M1, y1)
    p.line(M2, y1, M2, y2)
    p.line(SX, y3, SX, H)
    p.title("PART (P)", 0.05, 0.06)
    dw = 0
    if n.get("control_item"):
        p.delta(PX - 0.40, 0.22, 0.32, 0.32)
        dw = 0.42
    p.part_lines(n.get("_segs"), 0.12, 0.20, PX - 0.20, y3 - 0.24, (24, 40), dw)
    p.title("SUPP (V)", PX + 0.05, 0.06)
    p.text(n.get("supplier"), PX + 0.05, 0.15, M1 - PX - 0.09, 0.21, (16, 22))
    p.title("CUST", M1 + 0.12, 0.06)
    p.text(n.get("cust_code"), M1 + 0.12, 0.15, RX - M1 - 0.16, 0.21, (16, 22))
    p.title("STR LOC 1", PX + 0.05, y1 + 0.05)
    p.text(n.get("storage_loc"), PX + 0.08, y1 + 0.18, M2 - PX - 0.13, 0.24, (14, 20))
    p.title("QTY (Q)", M2 + 0.05, y1 + 0.05)
    p.text(n.get("quantity"), M2 + 0.05, y1 + 0.15, RX - M2 - 0.09, 0.22, (16, 22))
    if n.get("uom"):
        p.text(n["uom"], M2 + 0.12, y1 + 0.39, 0.4, 0.07, (6, 8))
    if region_d1(n.get("_region") or "EU") == "N":  # kutu etiketinde ASN barkodu gerekmez (Exhibit 4.9 notu)
        p.title("DELIVERY DOC/ASN (N)", PX + 0.05, y2 + 0.06)
        p.text(n.get("delivery_doc"), PX + 0.05, y2 + 0.20, RX - PX - 0.10, 0.24, (14, 22))
    else:
        p.title("LINE FEED LOC 2", PX + 0.05, y2 + 0.06)
        p.text(n.get("line_feed"), PX + 0.05, y2 + 0.20, RX - PX - 0.10, 0.24, (14, 22))
    di = n.get("serial_di") or "S"
    p.title("SERIAL NO (%s)" % di, 0.05, y3 + 0.07)
    p.text(n.get("serial"), 0.70, y3 + 0.04, SX - 0.74, 0.16, (14, 20))
    p.barcode(_serial_bc(p, n), 0, y3 + 0.25, SX, 0.30)
    p.title("DOCK CODE", SX + 0.04, y3 + 0.07, 6.5, PX - SX - 0.06)
    p.text(n.get("dock_code"), SX + 0.04, y3 + 0.20, PX - SX - 0.08, 0.34, (24, 40), "center")
    tx, vx = PX + 0.10, PX + 0.68
    p.title("DATE", tx, y3 + 0.08)
    p.text(n.get("_date_hr"), vx, y3 + 0.05, RX - vx - 0.05, 0.13, (10, 14))
    p.title("CONTAINER", tx, y3 + 0.27)
    p.text(n.get("container"), vx, y3 + 0.24, RX - vx - 0.05, 0.12, (9, 12))
    p.title("GROSS WGT", tx, y3 + 0.46)
    p.text(_gw(n), vx, y3 + 0.43, RX - vx - 0.05, 0.12, (9, 12))
    p.qr(n["_payload"], RX + (HALF_W - RX - 1.5) / 2, 0.09, 1.5)
    if n.get("_exp_hr") or n.get("_cash_hr"):
        p.title("EXP DATE" if n.get("_exp_hr") else "CASH DATE", RX + 0.22, y3 + 0.40)
        p.text(n.get("_exp_hr") or n.get("_cash_hr"), RX + 0.68, y3 + 0.33, HALF_W - RX - 0.75, 0.17, (12, 16))


DESIGN_X = [0, 1.40, 3.19, 6.0]
DESIGN_Y = [0, 0.69, 2.29, 2.76, 3.16, 3.55, 4.0]
EXH11 = ([0, 1.40, 3.19, 6.0], [0, 0.69, 2.29, 2.76, 3.16, 3.55, 4.0])
EXH12 = ([0, 1.87, 4.24, 8.0], [0, 1.02, 3.44, 4.14, 4.74, 5.33, 5.83])


def label_dims_mm(o: dict):
    """(genişlik, normal yükseklik, kutu yüksekliği) mm. 'auto' bölgeye göre: EU 6x8 (A5), diğerleri 4x6."""
    size = o.get("label_size") or "auto"
    if size == "auto":
        size = REGIONS.get(o.get("region") or "EU", REGIONS["EU"])[2]
    if size in LABEL_SIZES:
        return LABEL_SIZES[size]
    return (float(o.get("label_w_mm") or 203.2), float(o.get("label_h_mm") or 148.08), float(o.get("box_h_mm") or 74.04))


def geometry(o: dict):
    W, H, Hk = [v / 25.4 for v in label_dims_mm(o)]
    ref = EXH12 if W >= 7 else EXH11
    rx = [v * W / ref[0][3] for v in ref[0]]
    ry = [v * H / ref[1][6] for v in ref[1]]
    return {
        "full": {"W": W, "H": H, "xm": [[v, rx[i]] for i, v in enumerate(DESIGN_X)], "ym": [[v, ry[i]] for i, v in enumerate(DESIGN_Y)], "fs": min(W / FULL_W, H / FULL_H)},
        "box": {"W": W, "H": Hk, "xm": [[0, 0], [HALF_W, W]], "ym": [[0, 0], [HALF_H, Hk]], "fs": min(W / HALF_W, Hk / HALF_H)},
    }


def draw_label(be, n: dict, o: dict):
    g = geometry(o)
    G = g["box"] if n.get("half_size") else g["full"]
    p = Painter(be, G["W"], G["H"], o, G["xm"], G["ym"], G["fs"])
    if o.get("border", True) is not False:
        p.border()
    (draw_half if n.get("half_size") else draw_full)(p, n)
    return p.notes, G["W"], G["H"]


def stack_rows(PH, h, count):
    spare = PH - count * h
    if spare < -1e-6:
        return None
    gap = 0.3 if spare >= 0.3 * (count + 1) else 0
    top = (spare - gap * (count - 1)) / 2
    return [top + i * (h + gap) for i in range(count)]


def build_pdf(labels: list[dict], o: dict):
    """Etiketleri A4 sayfalara yerleştirip PDF bayt dizisi ve sığdırma notlarını döndürür."""
    setup_fonts()
    if o.get("page_mode") == "label":
        return build_pdf_label_pages(labels, o)
    PW, PH = 210 / 25.4, 297 / 25.4
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(PW * 72, PH * 72), pageCompression=1)
    c.setTitle("GTL Labels")
    c.setCreator("Ford GTL Label Manager (Python)")
    g = geometry(o)
    offx, offy = (o.get("offset_x_mm") or 0) / 25.4, (o.get("offset_y_mm") or 0) / 25.4
    if g["full"]["W"] > PW + 1e-6:
        raise ValueError("Etiket genişliği (%.1f mm) A4'ten büyük" % (g["full"]["W"] * 25.4))
    fr, br = stack_rows(PH, g["full"]["H"], 2), stack_rows(PH, g["box"]["H"], 4)
    if not fr:
        raise ValueError("2 normal etiket A4 yüksekliğine sığmıyor")
    if not br and o.get("half_mode") != "stock":
        raise ValueError("4 kutu etiketi A4 yüksekliğine sığmıyor")
    x0 = (PW - g["full"]["W"]) / 2 + offx
    notes: list[str] = []
    pages = 0

    def run(n, ytop, opts=o):
        ns, _, _ = draw_label(PdfBackend(c, x0, ytop, PH), n, opts)
        notes.extend("%s%s: %s" % (n.get("serial_di"), n.get("serial"), t) for t in ns)

    full = [n for n in labels if not n.get("half_size")]
    box = [n for n in labels if n.get("half_size")]
    for i in range(0, len(full), 2):
        for j, n in enumerate(full[i:i + 2]):
            run(n, fr[j] + offy)
        c.showPage()
        pages += 1
    if o.get("half_mode") == "stock":
        for i in range(0, len(box), 2):
            for j, n in enumerate(box[i:i + 2]):
                be = PdfBackend(c, x0, fr[j] + offy, PH)
                if o.get("border", True) is not False:
                    be.rect_stroke(0, 0, g["full"]["W"], g["full"]["H"], 0.5)
                cut = g["full"]["H"] - g["box"]["H"]
                be.dash(0, cut, g["full"]["W"], cut)
                be.grey("SUPPLIERS AREA - FOLD OVER OR CUT OFF FOR SHIPMENT", 0.06, cut - 0.06, 7)
                run(n, fr[j] + offy + cut, dict(o, border=False))
            c.showPage()
            pages += 1
    else:
        for i in range(0, len(box), 4):
            for j, n in enumerate(box[i:i + 4]):
                run(n, br[j] + offy)
            c.showPage()
            pages += 1
    c.save()
    return buf.getvalue(), notes, pages


def _draw_on_label_page(c, n, o, notes):
    """Etiket boyutunda bir sayfa çizer (kutu etiketi 'stock' modunda tam boy + suppliers area)."""
    g = geometry(o)
    stock = n.get("half_size") and o.get("half_mode") == "stock"
    G = g["full"] if (stock or not n.get("half_size")) else g["box"]
    c.setPageSize((G["W"] * 72, G["H"] * 72))
    if stock:
        be = PdfBackend(c, 0, 0, G["H"])
        cut = g["full"]["H"] - g["box"]["H"]
        if o.get("border", True) is not False:
            be.rect_stroke(0, 0, G["W"], G["H"], 0.5)
        be.dash(0, cut, G["W"], cut)
        be.grey("SUPPLIERS AREA - FOLD OVER OR CUT OFF FOR SHIPMENT", 0.06, cut - 0.06, 7)
        ns, _, _ = draw_label(PdfBackend(c, 0, cut, G["H"]), n, dict(o, border=False))
    else:
        ns, _, _ = draw_label(PdfBackend(c, 0, 0, G["H"]), n, o)
    notes.extend("%s%s: %s" % (n.get("serial_di"), n.get("serial"), t) for t in ns)
    c.showPage()


def build_pdf_label_pages(labels, o):
    """Her etiket kendi boyutunda bir sayfa (termal etiket yazıcısı / sertifikasyon için)."""
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pageCompression=1)
    c.setTitle("GTL Labels")
    c.setCreator("Ford GTL Label Manager (Python)")
    notes = []
    for n in labels:
        _draw_on_label_page(c, n, o, notes)
    c.save()
    return buf.getvalue(), notes, len(labels)


def label_pdf(n: dict, o: dict) -> bytes:
    """Tek etiketi kendi boyutundaki bir sayfaya çizer (önizleme / sertifikasyon dosyası)."""
    setup_fonts()
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf)
    c.setTitle("GTL Label %s" % LABEL_TYPE_FILE.get(n.get("label_type") or "CONTAINER", ""))
    c.setCreator("Ford GTL Label Manager (Python)")
    _draw_on_label_page(c, n, dict(o, half_mode="cut"), [])
    c.save()
    return buf.getvalue()


def certification_filename(n: dict) -> str:
    """GTL Technical Checks 7: SupplierCode_Master / _Container / _MixedMaster (+ Mixed, ILVSMixedMaster)."""
    return "%s_%s.pdf" % (n.get("supplier") or "SUPPLIER", LABEL_TYPE_FILE.get(n.get("label_type") or "CONTAINER", "Container"))


def build_load_list(items: list[dict], o: dict) -> bytes:
    """Mixed-Master Load List (BAO-1122-L Exhibit 6.1): parça bazında toplam miktar ve kutu sayısı,
    parça (P), miktar (Q) ve kutu sayısı için 0.5" Code 128 barkodlar; başlıkta ASN, fabrika, dock, tedarikçi (V)."""
    setup_fonts()
    groups: dict[str, dict] = {}
    for n in items:
        key = n.get("part") or ""
        if not key:
            continue
        g = groups.setdefault(key, {"part": key, "bc": n.get("_part_bc") or key.replace("-", " "), "qty": 0, "boxes": 0})
        q = int(n.get("quantity") or 0)
        cp = int(n.get("copies") or 1)
        g["qty"] += q * cp
        g["boxes"] += cp
    if not groups:
        raise ValueError("Yükleme listesi için parça numarası olan satır seçin")
    first = items[0]
    PW, PH = 210 / 25.4, 297 / 25.4
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(PW * 72, PH * 72))
    c.setTitle("Mixed-Master Load List")
    opts = dict(o, xdim=0.013)
    rows = list(groups.values())
    per_page = 9
    for pi in range(0, len(rows), per_page):
        be = PdfBackend(c, 0, 0, PH)
        p = Painter(be, PW, PH, opts)
        p.text("MIXED-MASTER LOAD LIST", 0.6, 0.45, PW - 1.2, 0.30, (24, 24), "center", bold=False, fixed=True)
        hy = 1.0
        for x, t, v in ((0.6, "Delivery note", first.get("delivery_doc") or ""), (2.4, "Plant Code", first.get("cust_code") or ""),
                        (3.6, "Dock Code", first.get("dock_code") or ""), (4.6, "Supplier", first.get("supplier") or "")):
            p.title(t.upper(), x, hy, 7)
            p.text(v, x, hy + 0.12, 1.6 if x < 1 else 1.0, 0.22, (16, 18), bold=x < 1)
        if first.get("supplier"):
            p.barcode("V" + first["supplier"], 5.55, hy, 2.15, 0.45, quiet=0.15)
        p.line(0.6, hy + 0.62, PW - 0.6, hy + 0.62, 0.8)
        y = hy + 0.75
        for x, t in ((0.6, "Part Number (P)"), (3.9, "Quantity (Q)"), (5.9, "No of Boxes")):
            p.text(t, x, y, 2.6, 0.18, (14, 14), bold=False, fixed=True)
        y += 0.35
        for r in rows[pi:pi + per_page]:
            p.barcode("P" + r["bc"], 0.6, y, 3.2, 0.5, quiet=0.12)
            p.text(r["part"], 0.6, y + 0.55, 3.0, 0.15, (12, 12), "center", bold=False, fixed=True)
            p.barcode("Q%d" % r["qty"], 3.9, y, 1.9, 0.5, quiet=0.12)
            p.text(str(r["qty"]), 3.9, y + 0.55, 1.6, 0.15, (12, 12), "center", bold=False, fixed=True)
            p.barcode(str(r["boxes"]), 5.9, y, 1.7, 0.5, quiet=0.12)
            p.text(str(r["boxes"]), 5.9, y + 0.55, 1.4, 0.15, (12, 12), "center", bold=False, fixed=True)
            y += 0.95
        c.showPage()
    c.save()
    return buf.getvalue()


def label_preview_png(n: dict, o: dict, dpi: int = 110) -> bytes:
    import pymupdf
    doc = pymupdf.open(stream=label_pdf(n, o), filetype="pdf")
    try:
        return doc[0].get_pixmap(dpi=dpi, alpha=False).tobytes("png")
    finally:
        doc.close()
