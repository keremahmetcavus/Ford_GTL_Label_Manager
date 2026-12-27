"""Ford GTL Label Manager – Etiket Denetleyici.

Şartname kontrolleri, barkod çözme (zxing-cpp), dosya okuma (PyMuPDF / Pillow),
hata işaretleme (Pillow) ve PDF rapor (reportlab).
"""
from __future__ import annotations

import datetime as _dt
import io
import math
import os
import re

from .core import FONT_DIR, setup_fonts
from .lazy import LazyModule

np = LazyModule("numpy")  # açılışı hızlandırmak için ilk kullanımda yüklenir
Image = LazyModule("PIL.Image")
ImageDraw = LazyModule("PIL.ImageDraw")
ImageFont = LazyModule("PIL.ImageFont")

RS, GS, EOT = "\x1e", "\x1d", "\x04"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
FORBIDDEN = re.compile(r"[%/$+]")
SERIAL_DIS = ["S", "3S", "4S", "5S", "M", "G"]
KNOWN_DIS = ["P", "Q", "V", "D", "B", "Z", "1T", "15D", "L", "20L", "N", "1P", "14D", "8V", "1L", "1J", "5J", "6J"] + SERIAL_DIS
RETIRED_DIS = {"C": "C (Part Number Suffix) artık kullanılmıyor", "18D": "18D (Global Date) henüz kullanılmıyor"}
# Ford QR şablonunda her zaman bulunması gereken DI'lar (değer yoksa boş bırakılır – GTL Technical Checks 1)
TEMPLATE_DIS = ["P", "Q", "V", "D", "8V", "B", "Z", "L", "1L"]
BLANK_OK = {"L", "1L", "20L", "N"}
SERIAL_DI_BY_TYPE = {"CONTAINER": ["S", "3S"], "MASTER": ["M", "4S"], "MIXED": ["5S"], "MIXED-MASTER": ["M", "4S", "G"]}
REGION_NAMES = {"EU": "Avrupa", "SA": "Güney Amerika", "NA": "Kuzey Amerika / Asya / Afrika"}
FILE_TYPE = {"CONTAINER": "CONTAINER", "MASTER": "MASTER", "MIXED": "MIXED", "MIXEDMASTER": "MIXED-MASTER", "ILVSMIXEDMASTER": "MIXED-MASTER"}
HATA, UYARI = "HATA", "UYARI"

# Bulgu kategorileri (arayüzdeki kontrol listesi için)
CATEGORIES = ["QR veri yapısı", "Seri numarası", "Barkodlar", "Okunur yazılar", "Ölçü ve yerleşim", "Dosya / sertifikasyon"]


def category_of(field: str) -> str:
    f = field.upper()
    if f.startswith("DOSYA") or "SERTIFIKASYON" in f or (f.startswith("ETIKET") and "ÖLÇÜ" not in f):
        return "Dosya / sertifikasyon"
    if "ÖLÇÜ" in f or "KONUM" in f or "BOYUT" in f or "SESSIZ" in f or "MODÜL" in f or "YÜKSEKLI" in f:
        return "Ölçü ve yerleşim"
    if "SERI" in f or "SERIAL" in f or "LABEL TYPE" in f:
        return "Seri numarası"
    if "BARKOD" in f or "CODE 128" in f:
        return "Barkodlar"
    if f.startswith("QR"):
        return "QR veri yapısı"
    return "Okunur yazılar"

STANDARDS = {
    "a5": {"name": "Normal etiket 203.2 × 148.08 mm (Exhibit 1.2)", "w": 8.0, "h": 5.83, "kind": "full", "xs": [0, 1.87, 4.24, 8.0], "ys": [0, 1.02, 3.44, 4.14, 4.74, 5.33, 5.83]},
    "4x6": {"name": "Normal etiket 152.4 × 101.6 mm (Exhibit 1.1)", "w": 6.0, "h": 4.0, "kind": "full", "xs": [0, 1.40, 3.19, 6.0], "ys": [0, 0.69, 2.29, 2.76, 3.16, 3.55, 4.0]},
    "box8": {"name": "Kutu etiketi 203.2 × 74.04 mm (Exhibit 4.9)", "w": 8.0, "h": 2.915, "kind": "half"},
    "box6": {"name": "Kutu etiketi 152.4 × 50.8 mm (Exhibit 4.9)", "w": 6.0, "h": 2.0, "kind": "half"},
}


def regions_for(std):
    if std["kind"] == "full":
        W, H = std["w"], std["h"]
        a, L = std["xs"][1] / W, std["xs"][2] / W
        r1, r2, r3, r4, r5 = [v / H for v in std["ys"][1:6]]
        return {"A1": [0, 0, a, r1], "A2": [a, 0, L, r1], "B1": [0, r1, L, r2], "C1": [0, r2, a, r3], "C2": [a, r2, L, r3], "D1": [0, r3, L, r4],
                "E1": [0, r4, L, r5], "F1": [0, r5, L, 1], "H1": [L, 0, 1, 0.74], "G1": [L, 0.60, 1, 0.86], "F2": [L, 0.78, 1, 1], "BOTTOM": [0, r5 - 0.03, 1, 1]}
    PX, RX, SX, M1, M2 = 0.378, 0.672, 0.293, 0.527, 0.548
    return {"B1": [0, 0, PX, 0.705], "A1": [PX, 0, M1, 0.2], "A2": [M1, 0, RX, 0.2], "C1": [PX, 0.2, M2, 0.445], "C2": [M2, 0.2, RX, 0.445],
            "D1": [PX, 0.445, RX, 0.705], "F1": [0, 0.705, SX, 1], "DOCK": [SX, 0.705, PX, 1], "E1": [PX, 0.705, RX, 1], "H1": [RX, 0, 1, 0.86], "F2": [RX, 0.70, 1, 1], "BOTTOM": [0, 0.705, 1, 1]}


BLOCK_FULL = {"supplier": "A1", "cust_code": "A2", "part": "B1", "quantity": "C2", "storage": "C1", "asn": "D1", "date": "E1", "container": "E1", "gross": "E1", "serial_bc": "F1", "serial_hr": "BOTTOM", "dock": "F2", "exp": "F2", "asn_bc": "D1"}
BLOCK_HALF = {"supplier": "A1", "cust_code": "A2", "part": "B1", "quantity": "C2", "storage": "C1", "asn": "D1", "date": "E1", "container": "E1", "gross": "E1", "serial_bc": "F1", "serial_hr": "F1", "dock": "DOCK", "exp": "F2", "asn_bc": "D1"}
TITLES_FULL = [("SUPP (V)", "A1", "4.1"), ("TO", "A2", "5.2.2"), ("CUST", "A2", "5.2.4"), ("PART (P)", "B1", "4.1"), ("STR LOC 1", "C1", "5.4.2"), ("QTY (Q)", "C2", "4.1"),
               ("DATE", "E1", "5.7.1"), ("CONTAINER", "E1", "5.7.2"), ("GROSS WGT", "E1", "5.7.3"), ("SERIAL NO", "F2", "4.1"), ("DOCK CODE", "F2", "5.9.3")]
TITLES_HALF = [("SUPP (V)", "A1", "4.1"), ("CUST", "A2", "Exh. 4.9"), ("PART (P)", "B1", "4.1"), ("STR LOC 1", "C1", "Exh. 4.9"), ("QTY (Q)", "C2", "4.1"), ("DATE", "E1", "Exh. 4.9"),
               ("CONTAINER", "E1", "Exh. 4.9"), ("GROSS WGT", "E1", "Exh. 4.9"), ("SERIAL NO", "F1", "4.1"), ("DOCK CODE", "DOCK", "Exh. 4.9")]
TITLE_WORDS = ["SUPP", "CUST", "PART (", "STR LOC", "QTY", "DATE", "CONTAINER", "GROSS", "SERIAL", "DOCK", "DELIVERY", "LINE FEED", "FINIS", "GPIRS", "CTRL", "LOT", "SHIFT", "W/C", "MADE IN", "ENG ALERT", "TO", "EXP"]
_TITLE_RES = [re.compile(r"(^|[^A-Z0-9])" + re.escape(k) + r"($|[^A-Z0-9])") for k in TITLE_WORDS]
MIN_TEXT_H = {"full": {"part": 0.30, "quantity": 0.25, "supplier": 0.25, "dock": 0.30, "serial_hr": 0.18},
              "half": {"part": 0.18, "quantity": 0.12, "supplier": 0.12, "dock": 0.18, "serial_hr": 0.09}}


def is_title(t):
    return any(r.search(t) for r in _TITLE_RES)


def readable(s):
    return str(s).replace("\x1e", "<RS>").replace("\x1d", "<GS>").replace("\x04", "<EOT>")


def yymmdd(v):
    m = re.match(r"^(\d{2})(\d{2})(\d{2})$", v or "")
    if not m:
        return None
    try:
        return _dt.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def hr_date(d):
    return "%02d%s%d" % (d.day, MONTHS[d.month - 1], d.year)


# ---------------------------------------------------------------- görüntü yardımcıları (g: 2B uint8 numpy dizisi)
def snap_rect(g, rect, tol=0.06):
    H, W = g.shape
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    out, n = list(rect), 0
    dark = g < 140

    def best(center, lo, hi, is_row):
        lim = H if is_row else W
        r = round(tol * (h if is_row else w))
        a, b = max(0, center - r), min(lim - 1, center + r)
        if b < a:
            return None
        lo, hi = max(0, lo), min(W if is_row else H, hi)
        if hi <= lo:
            return None
        frac = dark[a:b + 1, lo:hi].mean(axis=1) if is_row else dark[lo:hi, a:b + 1].mean(axis=0)
        cand = [a + i for i, f in enumerate(frac) if f > 0.85]
        return min(cand, key=lambda v: abs(v - center)) if cand else None

    specs = [(x0, y0, y1, False), (y0, x0, x1, True), (x1, y0, y1, False), (y1, x0, x1, True)]
    for i, (c, lo, hi, is_row) in enumerate(specs):
        v = best(int(round(c)), int(lo), int(hi), is_row)
        if v is not None:
            out[i] = v
            n += 1
    return out, n


def grow_to_ink(g, box, limit):
    H, W = g.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    ink = g < 110
    for _ in range(int(limit)):
        ch = False
        ys, ye = max(0, y0), min(H, y1)
        if x0 > 0 and ink[ys:ye, x0 - 1].any():
            x0 -= 1
            ch = True
        if x1 < W - 1 and ink[ys:ye, x1 + 1].any():
            x1 += 1
            ch = True
        xs, xe = max(0, x0), min(W, x1)
        if y0 > 0 and ink[y0 - 1, xs:xe].any():
            y0 -= 1
            ch = True
        if y1 < H - 1 and ink[y1 + 1, xs:xe].any():
            y1 += 1
            ch = True
        if not ch:
            break
    return [x0, y0, x1, y1]


def clearance(g, box, side, max_px, edge):
    H, W = g.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    out = []
    for k in range(9):
        if side in ("left", "right"):
            y = int(round(y0 + (0.25 + 0.5 * k / 8) * (y1 - y0)))
            y = min(max(y, 0), H - 1)
            d, x, st = 0, (x0 - 1 if side == "left" else x1 + 1), (-1 if side == "left" else 1)
            while 0 <= x < W and d < max_px:
                if g[y, x] < 110 and edge <= x < W - edge:
                    break
                x += st
                d += 1
            out.append(d if edge <= x < W - edge else max_px)
        else:
            x = int(round(x0 + (0.25 + 0.5 * k / 8) * (x1 - x0)))
            x = min(max(x, 0), W - 1)
            d, y, st = 0, (y0 - 1 if side == "top" else y1 + 1), (-1 if side == "top" else 1)
            while 0 <= y < H and d < max_px:
                if g[y, x] < 110 and edge <= y < H - edge:
                    break
                y += st
                d += 1
            out.append(d if edge <= y < H - edge else max_px)
    return min(out)


def bar_height(g, box):
    H, W = g.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    ym = int(round((y0 + y1) / 2))
    ym = min(max(ym, 0), H - 1)
    hs = []
    for k in range(25):
        x = int(round(x0 + 2 + (x1 - x0 - 4) * k / 24))
        if x < 0 or x >= W or g[ym, x] >= 128:
            continue
        a = b = ym
        while a > 0 and g[a - 1, x] < 128:
            a -= 1
        while b < H - 1 and g[b + 1, x] < 128:
            b += 1
        hs.append(b - a + 1)
    hs.sort()
    return hs[len(hs) // 2] if hs else (y1 - y0)


def x_dim(g, box):
    H, W = g.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    ya = int(round(y0 + 0.3 * (y1 - y0)))
    yb = max(ya + 1, int(round(y0 + 0.7 * (y1 - y0))))
    ya, yb = max(0, ya), min(H, yb)
    xa, xb = max(0, x0 - 2), min(W, x1 + 3)
    if yb <= ya or xb <= xa:
        return None
    col = np.sort(g[ya:yb, xa:xb], axis=0)[(yb - ya) // 2]
    row = (col < 128).astype(np.int8).tolist()
    runs, cur, n = [], row[0], 0
    for v in row:
        if v == cur:
            n += 1
        else:
            runs.append(n)
            cur, n = v, 1
    runs.append(n)
    if len(runs) > 2:
        runs = runs[1:-1]
    runs = [r for r in runs if r > 0]
    if not runs:
        return None
    s = sorted(runs)
    xe = s[int(len(s) * 0.08)]
    if not xe:
        return None
    mods = sum(max(1, round(r / xe)) for r in runs)
    return sum(runs) / mods


# ---------------------------------------------------------------- metin
def CONF(s):
    s = str(s or "").upper()
    s = re.sub(r"[OØ]", "0", s)
    s = re.sub(r"[I|]", "1", s)
    return s.replace(" ", "")


def lev(a, b):
    """Benzerlik oranı (0-1)."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    m, n = len(a), len(b)
    d = list(range(n + 1))
    for i in range(1, m + 1):
        p = d[0]
        d[0] = i
        for j in range(1, n + 1):
            t = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, p + (0 if a[i - 1] == b[j - 1] else 1))
            p = t
    return 1 - d[n] / max(m, n)


def units(tokens):
    for t in tokens:
        yield t
        for w in t.get("words") or []:
            yield w


def in_region(box, reg, wh, tol=0.035):
    cx = (box[0] + box[2]) / 2 / wh[0]
    cy = (box[1] + box[3]) / 2 / wh[1]
    return reg[0] - tol <= cx <= reg[2] + tol and reg[1] - tol <= cy <= reg[3] + tol


def region_px(r, wh):
    return [round(r[0] * wh[0]), round(r[1] * wh[1]), round(r[2] * wh[0]), round(r[3] * wh[1])]


def best_match(tokens, value, reg, wh):
    target = CONF(value)
    best = [0, None, False]
    for t in units(tokens):
        r = lev(CONF(t["text"]), target)
        inside = in_region(t["box"], reg, wh) if reg else True
        if r + (0.05 if inside else 0) > best[0] + (0.05 if best[2] else 0):
            best = [r, t, inside]
    return best


def vector_tokens(words, rect):
    x0, y0, x1, y1 = rect
    ws = []
    for w in words:
        cx, cy = (w["x0"] + w["x1"]) / 2, (w["y0"] + w["y1"]) / 2
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            ws.append({"t": w["t"], "a": w["x0"] - x0, "b": w["y0"] - y0, "c": w["x1"] - x0, "d": w["y1"] - y0})
    ws.sort(key=lambda w: (round(w["b"] / 4), w["a"]))
    lines = []
    for w in ws:
        h = w["d"] - w["b"]
        if lines:
            L = lines[-1]
            last = L[-1]
            lh = last["d"] - last["b"]
            mh = max(h, lh)
            if abs(w["b"] - last["b"]) < 0.35 * mh and -1 <= w["a"] - last["c"] < 0.9 * mh:
                L.append(w)
                continue
        lines.append([w])
    out = []
    for L in lines:
        box = [min(w["a"] for w in L), min(w["b"] for w in L), max(w["c"] for w in L), max(w["d"] for w in L)]
        words_ = [{"text": w["t"].upper(), "box": [w["a"], w["b"], w["c"], w["d"]], "conf": 1, "words": []} for w in L] if len(L) > 1 else []
        out.append({"text": " ".join(w["t"] for w in L).upper(), "box": box, "conf": 1, "words": words_})
    return out


# ---------------------------------------------------------------- QR içerik
def parse_payload(text):
    errs = []
    head = "[)>" + RS + "06" + GS
    if not text.startswith(head):
        errs.append("Başlık '[)>' var ama ardından <RS>06<GS> gelmiyor" if text.startswith("[)>")
                    else "Mesaj '[)><RS>06<GS>' başlığı ile başlamıyor (ISO/IEC 15434 Format 06)")
        m = re.match(r"^\[\)>.?\d{2}.?", text, re.S)
        body = text[m.end():] if m else text
    else:
        body = text[len(head):]
    if body.endswith(RS + EOT):
        body = body[:-2]
    else:
        errs.append("Mesaj <RS><EOT> ile bitmiyor (ISO/IEC 15434 kapanış)")
        body = re.sub(r"[\x1e\x04]+$", "", body)
    elems = []
    for p in [x for x in body.split(GS) if x]:
        m = re.match(r"^(\d{0,3}[A-Z])(.*)$", p, re.S)
        elems.append((m.group(1), m.group(2)) if m else ("?", p))
    return elems, errs


# ---------------------------------------------------------------- tek etiket denetimi
def check_label(res, std, codes, tokens, g, ppi, opts, text_src, size_known):
    F = res["findings"]
    H, W = g.shape
    wh = (W, H)
    regs = regions_for(std)
    half = std["kind"] == "half"
    blocks = BLOCK_HALF if half else BLOCK_FULL
    whole = [0, 0, W - 1, H - 1]

    def add(sev, field, ref, msg, expected="", found="", box=None, region=None):
        if not box and region:
            box = region_px(regs[region], wh)
        F.append({"sev": sev, "field": field, "ref": ref, "msg": msg, "expected": str(expected), "found": str(found), "box": box, "cat": category_of(field)})

    if size_known and res.get("size_mm"):
        wmm, hmm = res["size_mm"]
        ew, eh = std["w"] * 25.4, std["h"] * 25.4
        if opts["std"] in STANDARDS:
            if abs(wmm - ew) > 2 or abs(hmm - eh) > 2:
                add(HATA, "Etiket ölçüsü", "3.1 / Exh. 1.1-1.2", "Etiket ölçüsü seçilen standarttan farklı", "%.1f × %.1f mm" % (ew, eh), "%.1f × %.1f mm" % (wmm, hmm), whole)
        elif abs(wmm - ew) > 3 or abs(hmm - eh) > 3:
            add(HATA, "Etiket ölçüsü", "3.1 / Exh. 1.1-1.2", "Etiket ölçüsü hiçbir standart ölçüye uymuyor", "152.4×101.6 / 203.2×148.08 / kutu", "%.1f × %.1f mm" % (wmm, hmm), whole)

    # ---- QR
    qrs = [c for c in codes if c["format"] == "QR"]
    qbox, elems = None, []
    if not qrs:
        add(HATA, "QR", "5.11.1", "QR kod bulunamadı veya okunamadı", "Okunabilir QR (H1 bloğu)", "-", None, "H1")
    else:
        q = qrs[0]
        qbox = q["box"]
        if len(qrs) > 1:
            add(UYARI, "QR", "4.2", "Etikette birden fazla QR var", "1", len(qrs), qrs[1]["box"])
        res["payload"] = q["text"]
        if q["ec"] and q["ec"] != "Q":
            add(HATA if q["ec"] in ("L", "M") else UYARI, "QR hata düzeltme", "5.11.1", "QR hata düzeltme seviyesi Q (≈%25) olmalı", "Q", q["ec"], qbox)
        elems, perrs = parse_payload(q["text"])
        for e in perrs:
            add(HATA, "QR yapısı", "ISO/IEC 15434", e, "[)><RS>06<GS>…<RS><EOT>", readable(q["text"][:12]) + "…", qbox)
        if any(ord(c) > 126 for c in q["text"]):
            add(HATA, "QR karakter", "3.1", "QR verisinde İngilizce dışı karakter var", "ASCII", "", qbox)
        if ppi:
            qw = (qbox[2] - qbox[0]) / ppi
            modules = 17 + 4 * int(q["version"]) if q["version"] else None
            mod = qw / modules if modules else None
            if not half:
                if qw < 2.50:
                    add(HATA, "QR boyutu", "5.11.1", "QR boyutu yetersiz (≈2.549 × 2.586\")", "≥ 2.50\"", "%.2f\"" % qw, qbox)
                if mod and mod < 0.030:
                    add(HATA, "QR modül", "5.11.1", "QR modül boyutu ≈0.035\" olmalı", "≈ 0.035\"", "%.3f\" (v%s)" % (mod, q["version"]), qbox)
            elif qw < 1.47:
                add(HATA, "QR boyutu", "Exh. 4.9", "Kutu etiketinde QR en az 1.5\" olmalı", "≥ 1.50\"", "%.2f\"" % qw, qbox)
            if modules:
                mpx = (qbox[2] - qbox[0]) / modules
                edge = max(3, round(0.012 * W))
                gq = grow_to_ink(g, qbox, max(2, mpx * 0.8))
                cl = min(clearance(g, gq, s, round(4 * mpx) + 2, edge) for s in ("left", "right", "top", "bottom"))
                if cl < 3 * mpx:
                    add(UYARI, "QR sessiz alan", "ISO/IEC 18004", "QR etrafında yeterli boş alan yok", "≥ 4 modül", "%.1f modül" % (cl / mpx),
                        [round(qbox[0] - 4 * mpx), round(qbox[1] - 4 * mpx), round(qbox[2] + 4 * mpx), round(qbox[3] + 4 * mpx)])
        if not in_region(qbox, regs["H1"], wh, 0.04):
            add(UYARI, "QR konumu", "4.1 / Exh. 1.1", "QR, H1 bloğunda (sağ üst) değil", "H1", "", qbox)

    # ---- QR veri elemanları
    D = {}
    for di, val in elems:
        if di == "?":
            add(HATA, "QR veri", "4.2", "Veri tanımlayıcısı (DI) okunamayan eleman", "DI + değer", val[:20], qbox)
            continue
        if di in RETIRED_DIS:
            add(HATA, "QR veri", "4.2", "Kullanılmayan veri tanımlayıcısı: " + RETIRED_DIS[di], "Ford QR şablonu", di, qbox)
        elif di not in KNOWN_DIS:
            add(HATA, "QR veri", "Technical Checks 1", "Desteklenmeyen / tanınmayan veri tanımlayıcısı eklenmiş", "4.2 listesi", di, qbox)
        if di in D:
            add(HATA, "QR veri", "Technical Checks 1", "Aynı veri tanımlayıcısı birden fazla kullanılmış", di + " (1 kez)", di, qbox)
        else:
            D[di] = val
        if val[:1] == " ":
            add(HATA, "QR veri (%s)" % di, "Technical Checks 1", "DI ile değer arasında boşluk olmamalı", di + val.strip(), di + val, qbox)
        if FORBIDDEN.search(val):
            add(HATA, "QR veri (%s)" % di, "6.2", "% / $ + karakterleri kullanılamaz", "", val, qbox)
    sers = [d for d, _ in elems if d in SERIAL_DIS]
    sdi = sers[0] if sers else None
    region = opts.get("region") or "auto"
    if region not in REGION_NAMES:
        region = "NA" if ("20L" in D and "N" not in D) else ("EU" if "N" in D else ("EU" if std["w"] >= 7 else "NA"))
    res["region"] = region
    if qrs and elems:
        names = {"P": "Part", "Q": "Quantity", "V": "Supplier", "D": "Date", "8V": "Customer", "B": "Container", "Z": "Gross Weight",
                 "L": "Storage Loc", "1L": "Dock Code", "N": "ASN", "20L": "Line Feed Loc 2"}
        need = TEMPLATE_DIS + (["N"] if region in ("EU", "SA") else ["20L"])
        for di in need:
            if di in ("P", "Q"):
                continue  # P/Q etiket tipine bağlı: etiket tipi belirlendikten sonra denetlenir (aşağıda)
            if di not in D:
                blank = " (değer yoksa DI boş değerle yerinde kalmalı)" if di in BLANK_OK else ""
                add(HATA, "QR %s (%s)" % (names[di], di), "Technical Checks 1", "Ford QR şablonundaki zorunlu veri tanımlayıcısı yok" + blank, di + "…", "-", qbox)
            elif D[di].strip() == "" and di not in BLANK_OK:
                add(HATA, "QR %s (%s)" % (names[di], di), "4.2", "Zorunlu veri tanımlayıcısının değeri boş", di + "<değer>", di, qbox)
        if region in ("EU", "SA") and "N" in D and not D["N"].strip():
            add(UYARI, "QR ASN (N)", "5.6.1", "%s sevkiyatında ASN numarası beklenir (boş)" % REGION_NAMES[region], "N<ASN>", "N", qbox)
        if not sdi:
            add(HATA, "QR Serial", "4.2", "QR'da seri numarası yok", "S / 3S / M / 4S / 5S / G", "-", qbox)
        elif len(sers) > 1:
            add(HATA, "QR Serial", "Technical Checks 2", "QR'da birden fazla seri DI var – tam olarak bir seri DI olmalı", sdi, ", ".join(sers), qbox)
    P, Q, V, Dd, Bv, Z = D.get("P", ""), D.get("Q", ""), D.get("V", ""), D.get("D", ""), D.get("B", ""), D.get("Z", "")
    S = D[sdi] if sdi else ""
    if P:
        if "-" in P:
            add(HATA, "QR Part (P)", "5.3.2", "Barkod/QR'da parça no bölümleri BOŞLUK ile ayrılmalı (tire değil)", P.replace("-", " "), P, qbox)
        if len(P) > 30:
            add(HATA, "QR Part (P)", "App. E", "Parça no en fazla 30 karakter", "≤ 30", len(P), qbox)
    if Q:
        if not re.match(r"^\d+$", Q):
            add(HATA, "QR Quantity (Q)", "5.5.3", "Miktar sadece rakam olmalı (birim barkodlanmaz)", "rakam", Q, qbox)
        elif Q.startswith("0"):
            add(HATA, "QR Quantity (Q)", "5.5.3", "Miktar baştaki sıfırlar olmadan yazılmalı", Q.lstrip("0"), Q, qbox)
        elif len(Q) > 6:
            add(HATA, "QR Quantity (Q)", "5.5.3", "Miktar en fazla 6 hane", "≤ 6", Q, qbox)
    if V and not re.match(r"^[A-Z0-9]{5}$", V):
        add(HATA, "QR Supplier (V)", "5.1.1", "Tedarikçi GSDB kodu 5 alfanümerik karakter olmalı", "5 karakter", V, qbox)
    if "8V" in D and not re.match(r"^[A-Z0-9]{5}$", D["8V"]):
        add(HATA, "QR Customer (8V)", "5.2.4", "Müşteri kodu 5 karakter olmalı", "5 karakter", D["8V"], qbox)
    label_date = None
    if Dd:
        label_date = yymmdd(Dd)
        if not label_date:
            add(HATA, "QR Date (D)", "Tanımlar – Date", "Tarih QR'da YYMMDD biçiminde olmalı", "YYMMDD", Dd, qbox)
    if "15D" in D and not yymmdd(D["15D"]):
        add(HATA, "QR Exp Date (15D)", "Tanımlar – Date", "Son kullanma tarihi YYMMDD olmalı", "YYMMDD", D["15D"], qbox)
    if Bv:
        if "-" in Bv:
            add(HATA, "QR Container (B)", "5.7.2", "Barkodda container base-suffix BOŞLUK ile ayrılmalı", Bv.replace("-", " "), Bv, qbox)
        sg = [x for x in re.split(r"\s+", Bv.replace("-", " ")) if x]
        base_max = 8 if region == "EU" else 9  # BAO-1122-L 5.7.2: Avrupa'da base en fazla 8
        if sg and (len(sg[0]) > base_max or (len(sg) > 1 and len(sg[1]) > 5) or len(sg) > 2):
            add(HATA, "QR Container (B)", "5.7.2", "Container base en fazla %d%s, suffix en fazla 5 karakter" % (base_max, " (Avrupa)" if region == "EU" else ""),
                "BASE(%d) SUFFIX(5)" % base_max, Bv, qbox)
    if Z:
        if not re.match(r"^\d+$", Z):
            add(HATA, "QR Gross Weight (Z)", "5.7.3", "Ağırlık tam sayı olmalı (ondalık yok)", "tam sayı", Z, qbox)
        elif Z.startswith("0"):
            add(HATA, "QR Gross Weight (Z)", "App. E", "Ağırlık baştaki sıfırlar olmadan yazılmalı", Z.lstrip("0"), Z, qbox)
    if S:
        if not re.match(r"^[A-Z0-9]+$", S):
            add(HATA, "QR Serial", "5.9.1", "Seri no sadece harf/rakam olmalı", "", S, qbox)
        elif len(S) > 9:
            add(HATA, "QR Serial", "App. E", "Seri no en fazla 9 karakter", "≤ 9", S, qbox)
    if "1L" in D and len(D["1L"]) > 2:
        add(HATA, "QR Dock (1L)", "5.9.3", "Dock code en fazla 2 karakter", "≤ 2", D["1L"], qbox)
    if "L" in D and len(D["L"]) > 10:
        add(HATA, "QR Storage (L)", "5.4.2", "Storage loc en fazla 10 karakter", "≤ 10", D["L"], qbox)
    if "N" in D and len(D["N"]) > 8:
        add(HATA, "QR ASN (N)", "5.6.1", "Delivery Doc/ASN en fazla 8 karakter", "≤ 8", D["N"], qbox)
    if "20L" in D and len(D["20L"]) > 10:
        add(HATA, "QR Line Feed (20L)", "5.6.1", "Line Feed Loc 2 en fazla 10 karakter", "≤ 10", D["20L"], qbox)
    if "14D" in D and not yymmdd(D["14D"]):
        add(HATA, "QR CASH Date (14D)", "Tanımlar – Date", "CASH tarihi YYMMDD olmalı", "YYMMDD", D["14D"], qbox)
    for lp in ("1J", "5J", "6J"):
        if lp in D and (len(D[lp]) > 22 or not re.match(r"^[A-Z0-9]*$", D[lp])):
            add(HATA, "QR License Plate (%s)" % lp, "Tanımlar – License Plate", "Lisans plakası büyük harf/rakam, en fazla 22 karakter", "≤ 22 A/N", D[lp], qbox)
    # ---- etiket tipi ↔ seri DI (okunur etiket tipi yazısı veya dosya adından)
    lt_hint, lt_src = None, ""
    if tokens:
        g1 = [t["text"] for t in units(tokens) if in_region(t["box"], regs.get("G1", regs["H1"]), wh, 0.05) or in_region(t["box"], regs["A1"], wh, 0.02)]
        has_mixed, has_master = any("MIXED" in t for t in g1), any("MASTER" in t for t in g1)
        lt_hint = "MIXED-MASTER" if has_mixed and has_master else ("MIXED" if has_mixed else ("MASTER" if has_master else "CONTAINER"))
        lt_src = "etiketteki tip yazısı"
    else:
        m = re.search(r"_(CONTAINER|MASTER|MIXED|MIXEDMASTER|ILVSMIXEDMASTER)$", os.path.splitext(res["source"])[0].upper())
        if m:
            lt_hint, lt_src = FILE_TYPE[m.group(1)], "dosya adı"
    res["label_type"] = lt_hint or ""
    # Mixed-Master (M/4S) ve ILVS (G) karışık yükün tamamını temsil eder: parça no ve miktar taşımaz (QR'da P/Q boş veya yok),
    # 1D seri barkodu DI ile başlar (Ford GTL sertifikasyon geri bildirimi, BAO §4.2). Mixed (5S) kutu etiketinde P/Q boş olabilir,
    # diğer tiplerde P ve Q zorunlu.
    mm = lt_hint == "MIXED-MASTER" or sdi == "G"
    mixed = sdi == "5S"
    if qrs and elems:
        for di, nm in (("P", "Part"), ("Q", "Quantity")):
            if mm:
                if D.get(di, "").strip():
                    add(HATA, "QR %s (%s)" % (nm, di), "GTL geri bildirimi / 4.2",
                        "Mixed-Master etiketi karışık yükün tamamını temsil eder: parça no / miktar olmamalı (QR'da ve okunur yazıda); "
                        "parça ve miktar Mixed (5S) kutu etiketlerinde yer alır", di + " (boş) veya yok", di + D[di], qbox)
            elif di not in D:
                add(HATA, "QR %s (%s)" % (nm, di), "Technical Checks 1", "Ford QR şablonundaki zorunlu veri tanımlayıcısı yok", di + "…", "-", qbox)
            elif D[di].strip() == "" and not mixed:
                add(HATA, "QR %s (%s)" % (nm, di), "4.2", "Zorunlu veri tanımlayıcısının değeri boş", di + "<değer>", di, qbox)
    if sdi and lt_hint and sdi not in SERIAL_DI_BY_TYPE[lt_hint] and not (lt_hint == "CONTAINER" and lt_src == "etiketteki tip yazısı"):
        add(HATA, "QR Serial (etiket tipi)", "Technical Checks 2", "Seri DI etiket tipine uymuyor (%s: %s)" % (lt_src, lt_hint),
            " / ".join(SERIAL_DI_BY_TYPE[lt_hint]), sdi, qbox)
    res["fields"] = {"part": P, "qty": Q, "supplier": V, "serial": (sdi or "") + S, "date": Dd, "container": Bv, "gross": Z, "asn": D.get("N", ""), "dock": D.get("1L", "")}

    # ---- Code 128
    lin = [c for c in codes if c["format"] == "C128"]
    sb = None
    if S:
        # GTL Technical Checks 5: 1D seri barkodu = normalize seri no (DI'sız). Mixed-Master (M/4S) ve ILVS (G): DI barkodun
        # başında (BAO §4.2, Ford GTL geri bildirimi); okunur satırda DI basılmaz.
        exp = sdi + S if mm else S
        sb = next((c for c in lin if c["text"] == exp), None)
        if not sb:
            sb = next((c for c in lin if c["text"] == (S if mm else sdi + S)), None)
            if sb and mm:
                add(HATA, "Seri no barkodu", "4.2 / GTL geri bildirimi",
                    "Mixed-Master / ILVS etiketinde 1D seri barkodu seri DI (%s) ile başlamalı; DI okunur satıra basılmaz" % sdi, exp, sb["text"], sb["box"])
            elif sb:
                add(UYARI, "Seri no barkodu", "Technical Checks 5", "1D seri barkodu DI içeriyor; sertifikasyon örneğinde 1D seri DI'sız (normalize) seri no", S, sb["text"], sb["box"])
        if not sb:
            near = next((c for c in lin if c["text"].endswith(S) or S in c["text"]), None) or \
                next((c for c in lin if not c["text"].startswith("N") and in_region(c["box"], regs[blocks["serial_bc"]], wh, 0.03)), None)
            if near:
                msg = "Seri no barkodu QR'daki seri no ile aynı değil"
                add(HATA, "Seri no barkodu", "Technical Checks 5 / 5.8.1", msg, exp, near["text"], near["box"])
                sb = near
            else:
                add(HATA, "Seri no barkodu", "5.8.1", "Code 128 seri no barkodu bulunamadı / okunamadı", exp, "-", None, "F1")
    if "N" in D and D["N"].strip():
        ab = next((c for c in lin if c["text"] == "N" + D["N"]), None)
        if not ab:
            near = next((c for c in lin if D["N"] in c["text"] and c is not sb), None)
            if near:
                add(HATA, "ASN barkodu", "4.2 / 5.6.1", "ASN barkodu QR ile aynı değil ('N' DI ile başlamalı)", "N" + D["N"], near["text"], near["box"])
            elif not half and region in ("EU", "SA"):
                add(HATA, "ASN barkodu", "5.6.1", "%s sevkiyatında D1'de Delivery Doc/ASN için Code 128 barkod olmalı" % REGION_NAMES[region], "N" + D["N"], "-", None, "D1")
        elif not in_region(ab["box"], regs[blocks["asn_bc"]], wh, 0.03):
            add(UYARI, "ASN barkodu konumu", "5.6.1", "ASN barkodu D1 bloğunda değil", "D1", "", ab["box"])
    for c in lin:
        if (c["sym"] or "").startswith("]C1"):
            add(HATA, "Code 128", "6.4", "GS1/EAN-UCC (FNC1) Code 128 kullanılmış – yasak", "]C0", c["sym"], c["box"])
        if FORBIDDEN.search(c["text"]):
            add(HATA, "Code 128", "6.2", "% / $ + karakterleri kullanılamaz", "", c["text"], c["box"])
        if c is not sb and not c["text"].startswith("N") and not any(c["text"].startswith(d) for d in KNOWN_DIS):
            add(UYARI, "Ek barkod", "4.2", "Etiketteki ek barkod veri tanımlayıcısı ile başlamalı", "DI…", c["text"], c["box"])
        if ppi:
            hin = bar_height(g, c["box"]) / ppi
            is_s = c is sb
            minh = 0.25 if half else (0.35 if is_s else 0.25)
            if hin < minh - 0.01:
                add(HATA if is_s else UYARI, "Barkod yüksekliği", "5.8.1 / Exh. 4.9 / 6.3", "Barkod yüksekliği yetersiz", "≥ %.2f\"" % minh, "%.3f\"" % hin, c["box"])
            xd = x_dim(g, c["box"])
            if xd:
                xi = xd / ppi
                if xi < 0.0088 or xi > 0.0185:
                    add(HATA, "Barkod X boyutu", "6.3", "En ince çizgi (X) 0.010\"-0.017\" aralığında olmalı", "0.010-0.017\"", "≈%.4f\"" % xi, c["box"])
            qpx, edge = round(0.25 * ppi), max(3, round(0.008 * W))
            for side, nm in (("left", "sol"), ("right", "sağ")):
                cl = clearance(g, c["box"], side, qpx + 3, edge)
                if cl < qpx - round(0.02 * ppi):
                    b = c["box"]
                    zone = [b[0] - qpx, b[1], b[0], b[3]] if side == "left" else [b[2], b[1], b[2] + qpx, b[3]]
                    add(HATA, "Barkod sessiz alan", "6.1", "Code 128 %s tarafında en az 0.25\" boşluk olmalı" % nm, "≥ 0.25\"", "%.2f\"" % (cl / ppi), zone)
    if sb and not in_region(sb["box"], regs[blocks["serial_bc"]], wh, 0.03):
        add(UYARI, "Seri no barkodu konumu", "4.1", "Seri no barkodu F1 bloğunda (sol alt) değil", "F1", "", sb["box"])

    # ---- okunur yazılar (PDF metni)
    if text_src != "pdf" or not tokens:
        res["infos"].append("Okunur yazı kontrolü: görüntü dosyalarında yapılmaz (metin içeren PDF gerekir). QR, barkod ve ölçü kontrolleri yapıldı."
                            if text_src == "image" else
                            "PDF'te metin bulunamadı (taranmış PDF): okunur yazı kontrolü yapılmadı. QR, barkod ve ölçü kontrolleri yapıldı.")
        return
    res["hr_checked"] = True
    res["infos"].append("Okunur yazılar PDF metninden okundu (kesin).")

    def hr(fld, ref, value, block, size_key, label):
        if not value:
            return None
        reg = regs[block]
        r, tok, inside = best_match(tokens, value, reg, wh)
        if not tok or r < 0.6:
            cands = [t for t in units(tokens) if in_region(t["box"], reg, wh, 0) and not is_title(t["text"]) and len(CONF(t["text"])) >= 1]
            if re.match(r"^\d+$", value):
                num = [t for t in cands if re.match(r"^\d+$", CONF(t["text"]))]
                if num:
                    cands = num
            if cands:
                big = cands[0]
                for t in cands[1:]:
                    if (t["box"][3] - t["box"][1]) > (big["box"][3] - big["box"][1]):
                        big = t
                add(HATA, label, ref, "Okunur yazı QR verisiyle uyuşmuyor", value, big["text"], big["box"])
                return None
            add(HATA, label, ref, "Okunur yazı bulunamadı", value, "-", None, block)
            return None
        if r < 0.9:
            add(HATA, label, ref, "Okunur yazı QR verisiyle uyuşmuyor", value, tok["text"], tok["box"])
            return tok
        if not inside:
            add(UYARI, label, "4.1 / Exh. 1.1", "Yazı beklenen blokta değil (%s)" % block, block, tok["text"], tok["box"])
        if size_key and ppi:
            hmin = MIN_TEXT_H[std["kind"]].get(size_key)
            hin = (tok["box"][3] - tok["box"][1]) / ppi
            if hmin and hin < hmin:
                add(UYARI, label, "App. D / E", "Yazı yüksekliği küçük (yaklaşık ölçüm)", "≥ %.2f\"" % hmin, "%.2f\"" % hin, tok["box"])
        return tok

    hr("supplier", "5.1.1", V, blocks["supplier"], "supplier", "Supplier (V)")
    if "8V" in D:
        hr("cust", "5.2.4", D["8V"], blocks["cust_code"], None, "Cust. Code")
    if P:
        segs = [x for x in re.split(r"\s+", P.replace("-", " ")) if x]
        reg = regs[blocks["part"]]
        for sg in segs:
            hr("part", "5.3.2", sg, blocks["part"], "part", "Part (P) – " + sg)
        for t in units(tokens):
            if len(segs) > 1 and CONF(t["text"]) == CONF(" ".join(segs)) and " " in t["text"] and in_region(t["box"], reg, wh):
                add(HATA, "Part (P)", "5.3.2", "Okunur parça no TİRE ile ayrılmalı", "-".join(segs), t["text"], t["box"])
                break
    if Q:
        hr("qty", "5.5.3", Q.lstrip("0") or Q, blocks["quantity"], "quantity", "Quantity (Q)")
        for t in units(tokens):
            tt = t["text"].strip()
            if re.match(r"^0+\d+$", tt) and tt.lstrip("0") == Q.lstrip("0") and in_region(t["box"], regs[blocks["quantity"]], wh):
                add(HATA, "Quantity (Q)", "5.5.3", "Okunur miktar baştaki sıfırları göstermemeli", Q.lstrip("0"), t["text"], t["box"])
                break
    if S:
        hr("serial", "5.9.1", S, blocks["serial_hr"], "serial_hr", "Serial No (HR)")
    if "1L" in D:
        hr("dock", "5.9.3", D["1L"], blocks["dock"], "dock", "Dock Code")
    if "L" in D:
        hr("storage", "5.4.2", D["L"], blocks["storage"], None, "Storage Loc")
    if region in ("EU", "SA") and D.get("N"):
        hr("asn", "5.6.1", D["N"], blocks["asn"], None, "Delivery Doc/ASN")
    if region == "NA" and D.get("20L"):
        hr("linefeed", "5.6.1", D["20L"], blocks["asn"], None, "Line Feed Loc 2")
    if Bv:
        sg = [x for x in re.split(r"\s+", Bv.replace("-", " ")) if x]
        hr("container", "5.7.2", "-".join(sg), blocks["container"], None, "Container")
        if len(sg) == 2:
            for t in units(tokens):
                if CONF(t["text"]) == CONF(" ".join(sg)) and " " in t["text"] and in_region(t["box"], regs[blocks["container"]], wh):
                    add(HATA, "Container", "5.7.2", "Okunur container base-suffix TİRE ile ayrılmalı", "-".join(sg), t["text"], t["box"])
                    break
    if Z:
        tok = hr("gross", "5.7.3", Z, blocks["gross"], None, "Gross Weight")
        if tok:
            line = next((t for t in tokens if t is tok or tok in (t.get("words") or [])), tok)
            if not re.search(r"\b(KG|LB|LBS|KGS)\b", line["text"]):
                add(UYARI, "Gross Weight", "5.7.3", "Ağırlık biriminin (KG/LB) yanında yazılması beklenir", Z + " KG", line["text"], line["box"])
    date_toks = []
    for t in units(tokens):
        s = t["text"].strip()
        s2 = CONF(s[:2]) + s[2:5].replace("0", "O") + CONF(s[5:]) if len(s) == 9 else s
        if re.match(r"^\d{2}[A-Z]{3}\d{4}$", s2) and s2[2:5] in MONTHS:
            date_toks.append((s2, t))
        elif re.match(r"^\d{1,4}[./-]\d{1,2}[./-]\d{2,4}$", s):
            add(HATA, "Tarih biçimi", "5.7.1 / Tanımlar", "Okunur tarih DDMMMYYYY biçiminde olmalı (örn. 25DEC2025)", "DDMMMYYYY", s, t["box"])
    if label_date:
        want = hr_date(label_date)
        if not any(s == want for s, _ in date_toks):
            other = [(s, t) for s, t in date_toks if in_region(t["box"], regs[blocks["date"]], wh)]
            if other:
                add(HATA, "Label Date", "5.7.1", "Okunur tarih QR'daki tarihle (D) uyuşmuyor", want, other[0][0], other[0][1]["box"])
            else:
                add(HATA, "Label Date", "5.7.1", "Okunur etiket tarihi bulunamadı (DDMMMYYYY)", want, "-", None, blocks["date"])
    if "15D" in D and yymmdd(D["15D"]):
        want = hr_date(yymmdd(D["15D"]))
        if not any(s == want for s, _ in date_toks):
            add(HATA, "Exp Date", "5.9.2", "Okunur son kullanma tarihi bulunamadı / uyuşmuyor", want, "-", None, blocks["exp"])
    if not half:
        reg = regs["A2"]
        ford = [t for t in tokens if "FORD" in t["text"] and in_region(t["box"], reg, wh)]
        if not ford:
            other = sorted([t for t in tokens if in_region(t["box"], reg, wh, 0) and len(t["text"]) > 3 and not is_title(t["text"]) and not re.match(r"^[A-Z0-9]{5}$", t["text"])],
                           key=lambda t: t["box"][1])
            if other:
                add(HATA, "Customer", "5.2.2", "Müşteri fabrika adı 'FORD' ile başlamalı (A2 bloğu)", "FORD …", other[0]["text"], other[0]["box"])
            else:
                add(HATA, "Customer", "5.2.2", "Müşteri fabrika adı 'FORD' ile başlamalı (A2 bloğu)", "FORD …", "-", None, "A2")
        elif not ford[0]["text"].strip().startswith("FORD"):
            add(HATA, "Customer", "5.2.2", "Müşteri adı FORD ile başlamalı", "FORD …", ford[0]["text"], ford[0]["box"])
    for ttl, blk, ref in (TITLES_HALF if half else TITLES_FULL):
        key = CONF(ttl)
        hit = next((t for t in units(tokens) if key in CONF(t["text"]) or lev(CONF(t["text"])[:len(key) + 2], key) > 0.85), None)
        if not hit:
            add(HATA, "Başlık", ref, "Blok başlığı bulunamadı: '%s'" % ttl, ttl, "-", None, blk)
    if region in ("EU", "SA"):
        if not any(re.search(r"DELIVERY|ASN", t["text"]) for t in tokens):
            add(HATA, "Başlık", "4.1 / 5.6.1", "%s: D1 başlığı 'DELIVERY DOC/ASN NUMBER (N)' olmalı" % REGION_NAMES[region], "DELIVERY DOC/ASN NUMBER (N)", "-", None, "D1")
    elif not any(re.search(r"LINE ?FEED", t["text"]) for t in tokens):
        add(HATA, "Başlık", "4.1 / 5.6.1", "%s: D1 başlığı 'LINE FEED LOC 2' olmalı" % REGION_NAMES[region], "LINE FEED LOC 2", "-", None, "D1")
    if sdi:
        for t in tokens:
            m = re.search(r"SERIAL\s*NO\s*\(?\s*([0-9]?[A-Z0-9])\s*\)?", t["text"])
            if m:
                if m.group(1) != sdi:
                    add(HATA, "Serial başlığı", "Exh. 3", "Seri no başlığındaki DI QR'daki DI ile aynı olmalı", "SERIAL NO (%s)" % sdi, t["text"], t["box"])
                break
        if not half and sdi in ("M", "4S", "5S", "G") and lt_hint == "CONTAINER":
            exp_t = {"M": "MASTER", "4S": "MASTER / MIXED MASTER", "5S": "MIXED", "G": "MIXED MASTER"}[sdi]
            add(HATA, "Label Type", "5.10 / Exh. 5.2-6.2", "Seri DI'a göre G1 bloğunda etiket tipi yazısı bekleniyor", exp_t, "-", None, "G1")
    for t in tokens:
        if re.search(r"[ÇĞİÖŞÜçğıöşü]", t["text"]):
            add(HATA, "Dil", "3.1", "Etiket dili sadece İngilizce olmalı", "", t["text"], t["box"])
            break


# ---------------------------------------------------------------- sayfa denetimi
def choose_std(w, h, ppi, forced):
    if forced in STANDARDS:
        return forced
    best, bd = None, 1e9
    for k, s in STANDARDS.items():
        d = abs(w / ppi - s["w"]) + abs(h / ppi - s["h"]) if ppi else abs(w / h - s["w"] / s["h"]) * 3
        if d < bd:
            bd, best = d, k
    return best


def _new_result(source, page, index, ppi=None, ppi_src=""):
    return {"source": source, "page": page, "index": index, "findings": [], "infos": [], "fields": {}, "payload": "",
            "ppi": ppi, "ppiSrc": ppi_src, "size_mm": None, "std": "", "rect": None}


# Etiket sınırı bilinmeyen sayfada (ör. A4'te birden çok etiket) QR'dan etiket tahmini: (standart, QR / etiket genişliği, QR sağ kenarı, QR üst kenarı)
QR_LAYOUTS = [("a5", 0.319, 0.927, 0.034), ("a5", 0.427, 0.982, 0.018), ("a5", 0.319, 0.982, 0.026), ("4x6", 0.426, 0.981, 0.018),
              ("box8", 0.25, 0.96, 0.045), ("box6", 0.25, 0.96, 0.045)]


def check_page(page, codes, opts):
    g, ppi, results = page["gray"], page["ppi"], []
    gh, gw = g.shape
    qrs = [c for c in codes if c["format"] == "QR"]
    for idx, q in enumerate(qrs, start=1):
        res = _new_result(page["source"], page["pageNo"], idx, ppi, page["ppiSrc"])
        rect, how = None, ""
        if page.get("sizeIn"):
            for s in STANDARDS.values():
                if abs(page["sizeIn"][0] - s["w"]) < 0.12 and abs(page["sizeIn"][1] - s["h"]) < 0.12:
                    rect, how = [0, 0, gw, gh], "sayfa"
                    break
        if not rect:
            qx0, qy0, qx1 = q["box"][0], q["box"][1], q["box"][2]
            qw = qx1 - qx0
            forced = opts["std"] if opts["std"] in STANDARDS else None
            kind = STANDARDS[forced]["kind"] if forced else (("full" if qw / ppi >= 2.1 else "half") if ppi else "full")
            # Olası etiket boyutu × QR yerleşimi (genişlik oranı, sağ kenar, üst kenar): çerçevesi en iyi oturan seçilir
            best = None
            for sk, frac, fx, fy in QR_LAYOUTS:
                s = STANDARDS[sk]
                if s["kind"] != kind or (forced and sk != forced):
                    continue
                Wp = s["w"] * ppi if ppi else qw / frac
                Hp = Wp * s["h"] / s["w"]
                r1 = [round(qx1 - fx * Wp), round(qy0 - fy * Hp), round(qx1 - fx * Wp + Wp), round(qy0 - fy * Hp + Hp)]
                r1 = [max(0, r1[0]), max(0, r1[1]), min(gw, r1[2]), min(gh, r1[3])]
                r2, n = snap_rect(g, r1)
                score = (n if n >= 3 else 0, -sum(abs(a - b) for a, b in zip(r1, r2)) if n >= 3 else 0,
                         -round(abs(qw / ppi - frac * s["w"]), 1) if ppi else 0)  # çerçeve yoksa QR ölçüsü en yakın yerleşim
                if best is None or score > best[0]:
                    best = (score, r1, r2)
            rect = best[1]
            if best[0][0]:
                rect, how = [int(v) for v in best[2]], "çerçeve"
            else:
                res["infos"].append("Etiket çerçevesi bulunamadı; etiket sınırları QR konumundan tahmin edildi (konum kontrolleri yaklaşık).")
        x0, y0, x1, y1 = rect
        W, H = x1 - x0, y1 - y0
        if W < 10 or H < 10:
            continue
        lg = g[y0:y1, x0:x1]
        sk = choose_std(W, H, ppi, opts["std"])
        std = STANDARDS[sk]
        res["std"], res["rect"] = sk, rect
        lppi = ppi
        if not lppi:
            lppi = W / std["w"]
            res["ppiSrc"] = "etiket genişliğinden (%s varsayımı)" % std["name"]
            res["infos"].append("Görüntüde DPI bilgisi yok: ölçek etiket genişliğinden türetildi; mutlak etiket ölçüsü doğrulanamaz.")
        res["ppi"] = lppi
        lc = []
        for c in codes:
            cx, cy = (c["box"][0] + c["box"][2]) / 2, (c["box"][1] + c["box"][3]) / 2
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                lc.append(dict(c, box=[c["box"][0] - x0, c["box"][1] - y0, c["box"][2] - x0, c["box"][3] - y0]))
        size_known = bool(ppi) and how in ("çerçeve", "sayfa")
        if size_known:
            res["size_mm"] = [W / ppi * 25.4, H / ppi * 25.4]
        tokens = vector_tokens(page["words"], rect) if page.get("words") else []
        text_src = "pdf" if page.get("words") else ("image" if page.get("isImage") else "none")
        check_label(res, std, lc, tokens, lg, lppi, opts, text_src, size_known)
        results.append(res)
    return results


def check_batch(results):
    seen = {}
    for r in results:
        s = (r.get("fields") or {}).get("serial")
        if not s:
            continue
        if s in seen:
            o = seen[s]
            r["findings"].append({"sev": HATA, "field": "Seri no tekrar", "ref": "8.1 / 8.2", "msg": "Seri no aynı dosyalardaki başka bir etiketle aynı (benzersiz olmalı)",
                                  "expected": "benzersiz", "found": "%s (= %s s.%s #%s)" % (s, o["source"], o["page"], o["index"]), "box": None})
        else:
            seen[s] = r
    for r in results:
        for f in r["findings"]:
            f.setdefault("cat", category_of(f["field"]))
        r["findings"].sort(key=lambda f: (0 if f["sev"] == HATA else 1, f["box"][1] if f["box"] else 1e9, f["box"][0] if f["box"] else 0))
        for i, f in enumerate(r["findings"], start=1):
            f["no"] = i
        r["nErr"] = sum(1 for f in r["findings"] if f["sev"] == HATA)
        r["nWarn"] = sum(1 for f in r["findings"] if f["sev"] == UYARI)
        r["ok"] = r["nErr"] == 0


# ---------------------------------------------------------------- barkod çözme (zxing-cpp)
def decode(rgb: np.ndarray):
    import zxingcpp
    fmts = zxingcpp.BarcodeFormat.QRCode | zxingcpp.BarcodeFormat.Code128
    gray = to_gray(rgb)
    try:
        rs = zxingcpp.read_barcodes(gray, formats=fmts, try_rotate=True, try_downscale=True, text_mode=zxingcpp.TextMode.Plain)
    except TypeError:  # eski sürümler
        rs = zxingcpp.read_barcodes(gray, formats=fmts)
    out = []
    for r in rs:
        if getattr(r, "valid", True) is False:
            continue
        name = str(r.format)
        fmt = "QR" if "QR" in name.upper() else ("C128" if "128" in name else "")
        if not fmt:
            continue
        p = r.position
        xs = [p.top_left.x, p.top_right.x, p.bottom_left.x, p.bottom_right.x]
        ys = [p.top_left.y, p.top_right.y, p.bottom_left.y, p.bottom_right.y]
        b = bytes(r.bytes or b"")
        text = b.decode("latin-1") if b else r.text
        extra = getattr(r, "extra", None) or {}
        version = str(extra.get("Version", "")) if isinstance(extra, dict) else ""
        rot = getattr(r, "rotation", None)
        if rot is None:
            rot = getattr(r, "orientation", 0)
        out.append({"format": fmt, "text": text, "box": [min(xs), min(ys), max(xs), max(ys)], "sym": r.symbology_identifier or "",
                    "ec": r.ec_level or "", "version": version, "orientation": rot or 0})
    return out


def to_gray(rgb: np.ndarray) -> np.ndarray:
    if rgb.ndim == 2:
        return rgb
    return ((rgb[..., 0].astype(np.uint32) * 299 + rgb[..., 1].astype(np.uint32) * 587 + rgb[..., 2].astype(np.uint32) * 114) // 1000).astype(np.uint8)


# ---------------------------------------------------------------- dosya okuma
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff")


def load_file(path, opts, status=lambda m: None):
    name = os.path.basename(path)
    pages = []
    if path.lower().endswith(".pdf"):
        import pymupdf
        doc = pymupdf.open(path)
        try:
            for pno in range(doc.page_count):
                status("%s: sayfa %d/%d okunuyor…" % (name, pno + 1, doc.page_count))
                page = doc[pno]
                sc = opts["dpi"] / 72.0
                pix = page.get_pixmap(dpi=opts["dpi"], alpha=False, colorspace=pymupdf.csRGB)
                rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()
                words = []
                try:
                    rm = page.rotation_matrix
                    d = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)

                    def flush(cur, fh):
                        if not cur:
                            return
                        bl = cur[0][1]
                        a = pymupdf.Point(cur[0][2], bl - fh * 0.78) * rm
                        b = pymupdf.Point(cur[-1][3], bl + fh * 0.12) * rm
                        words.append({"t": "".join(ch for ch, *_ in cur), "x0": min(a.x, b.x) * sc, "x1": max(a.x, b.x) * sc,
                                      "y0": min(a.y, b.y) * sc, "y1": max(a.y, b.y) * sc})

                    # Kelimeler karakter konumlarından kurulur: farklı satıra/geri giden
                    # karakter yeni kelime başlatır (PyMuPDF yakın satırları tek span yapabilir).
                    for blk in d.get("blocks", []):
                        for ln in blk.get("lines", []):
                            for sp in ln.get("spans", []):
                                fh = sp["size"]
                                cur = []
                                for chd in sp.get("chars", []):
                                    ch = chd["c"]
                                    ox, oy = chd["origin"]
                                    x0c, x1c = chd["bbox"][0], chd["bbox"][2]
                                    if ch.isspace():
                                        flush(cur, fh)
                                        cur = []
                                        continue
                                    if cur:
                                        _, py, _, px1 = cur[-1]
                                        if abs(oy - py) > 0.3 * fh or x0c < px1 - 0.25 * fh or x0c - px1 > 0.5 * fh:
                                            flush(cur, fh)
                                            cur = []
                                    cur.append((ch, oy, x0c, x1c))
                                flush(cur, fh)
                except Exception:
                    words = []
                r = page.rect
                pages.append({"rgb": rgb, "ppi": opts["dpi"], "ppiSrc": "PDF", "words": words if len(words) >= 8 else None,
                              "source": name, "pageNo": pno + 1, "sizeIn": [r.width / 72, r.height / 72], "isImage": False})
        finally:
            doc.close()
        return pages
    im = Image.open(path)
    dpi = im.info.get("dpi")
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    rgb = np.array(im.convert("RGB"))
    ppi, src = None, ""
    try:
        if dpi and float(dpi[0]) > 50:
            ppi, src = float(dpi[0]), "görüntü DPI bilgisi"
    except (TypeError, ValueError):
        pass
    if not ppi and opts.get("imageDpi"):
        ppi, src = float(opts["imageDpi"]), "kullanıcı DPI ayarı"
    h, w = rgb.shape[:2]
    pages.append({"rgb": rgb, "ppi": ppi, "ppiSrc": src, "words": None, "source": name, "pageNo": 1,
                  "sizeIn": [w / ppi, h / ppi] if ppi else None, "isImage": True})
    return pages


def prepare_page(pg):
    codes = decode(pg["rgb"])
    q = next((c for c in codes if c["format"] == "QR"), None)
    if q and round(q["orientation"] / 90) % 4 != 0:
        for k in (1, 2, 3):
            r2 = np.ascontiguousarray(np.rot90(pg["rgb"], -k))
            cd = decode(r2)
            q2 = next((c for c in cd if c["format"] == "QR"), None)
            if q2 and round(q2["orientation"] / 90) % 4 == 0:
                pg["rgb"], codes, pg["words"] = r2, cd, None
                if pg.get("sizeIn") and k % 2 == 1:
                    pg["sizeIn"] = [pg["sizeIn"][1], pg["sizeIn"][0]]
                break
    pg["gray"] = to_gray(pg["rgb"])
    return codes


def _finding(sev, field, ref, msg, expected="", found="", box=None):
    return {"sev": sev, "field": field, "ref": ref, "msg": msg, "expected": expected, "found": found, "box": box, "cat": "Dosya / sertifikasyon"}


def _file_checks(name, labs):
    """Sertifikasyon gönderim kuralları (GTL Technical Checks 7): dosya başına tek etiket, dosya adı SupplierCode_Tip."""
    real = [r for r in labs if r.get("fields")]
    if len(real) > 1:
        for r in real:
            r["infos"].append("Dosyada %d etiket var: sertifikasyon gönderiminde her etiket ayrı dosya olmalı." % len(real))
    stem = os.path.splitext(name)[0]
    m = re.match(r"^([A-Za-z0-9]{5})_(Container|Master|MixedMaster|Mixed|ILVSMixedMaster)$", stem, re.I)
    for r in real:
        v = r["fields"].get("supplier", "")
        if not m:
            r["infos"].append("Sertifikasyon dosya adı önerisi: %s_Container / _Master / _MixedMaster" % (v or "SupplierCode"))
        elif v and m.group(1).upper() != v:
            r["findings"].append(_finding(UYARI, "Dosya adı", "Technical Checks 7", "Dosya adındaki tedarikçi kodu QR'daki (V) ile aynı değil", v + "_" + m.group(2), stem))


def run_check(files, opts, status=lambda m: None):
    """Tüm dosyaları denetler; sonuç listesi döndürür."""
    results = []
    for path in files:
        name = os.path.basename(path)
        try:
            pages = load_file(path, opts, status)
        except Exception as e:
            r = _new_result(name, 0, 0)
            r["findings"].append({"sev": HATA, "field": "Dosya", "ref": "-", "msg": "Dosya açılamadı: %s" % e, "expected": "", "found": "", "box": None})
            r["path"] = path
            results.append(r)
            continue
        file_labels = []
        for pg in pages:
            status("%s s.%d: barkodlar okunuyor…" % (pg["source"], pg["pageNo"]))
            codes = prepare_page(pg)
            labs = check_page(pg, codes, opts)
            if not labs:
                r = _new_result(pg["source"], pg["pageNo"], 0)
                r["findings"].append({"sev": HATA, "field": "Etiket", "ref": "-", "msg": "Sayfada okunabilir QR kod / etiket bulunamadı", "expected": "", "found": "", "box": None})
                h, w = pg["gray"].shape
                r["rect"] = [0, 0, w, h]
                labs.append(r)
            for r in labs:
                r["_rgb"], r["path"] = pg["rgb"], path
                if pg.get("isImage"):
                    if pg.get("ppi") and pg["ppi"] < 295:
                        r["findings"].append(_finding(UYARI, "Dosya çözünürlüğü", "Technical Checks 7", "Raster görüntü en az 300 DPI olmalı (düşük çözünürlükte barkodlar okunamayabilir)", "≥ 300 dpi", "%d dpi" % round(pg["ppi"])))
                    elif not pg.get("ppi"):
                        r["infos"].append("Görüntüde DPI bilgisi yok; sertifikasyon gönderiminde raster görüntüler en az 300 DPI olmalı.")
            file_labels.extend(labs)
        _file_checks(name, file_labels)
        results.extend(file_labels)
    check_batch(results)
    for r in results:
        r["annot"] = annotate(r)
        r["audit"] = audit(r)
        r.pop("_rgb", None)
    return results


# ---------------------------------------------------------------- QR içerik tablosu ve doğruluk
DI_NAMES = {"P": "Part", "Q": "Quantity", "V": "Supplier", "D": "Label Date", "8V": "Cust. Code", "B": "Container", "Z": "Gross Weight",
            "L": "Storage Loc", "1L": "Dock Code", "N": "ASN / Delivery Doc", "20L": "Line Feed Loc 2", "1P": "Sup. Part #", "1T": "Lot/Batch",
            "15D": "Exp Date", "14D": "CASH Date", "1J": "License Plate", "5J": "License Plate", "6J": "License Plate"}
# Okunur yazı bulgusunun alan adı → QR'daki DI (etiketteki yazı QR içeriğiyle uyuşmuyorsa QR satırı geçmez)
_HR_DI = {"Supplier (V)": "V", "Cust. Code": "8V", "Part (P)": "P", "Quantity (Q)": "Q", "Serial No (HR)": "S", "Dock Code": "1L", "Storage Loc": "L",
          "Delivery Doc/ASN": "N", "Line Feed Loc 2": "20L", "Container": "B", "Gross Weight": "Z", "Label Date": "D", "Exp Date": "15D"}
STRUCT = "yapı"


def _finding_di(f):
    """Bulgunun ait olduğu QR elemanı: DI, "S" (seri no), STRUCT (QR yapısı) veya None (QR içeriği dışı kontrol)."""
    fld = f["field"]
    if fld.startswith("QR Serial") or fld == "Seri no tekrar":
        return "S"
    m = re.match(r"^QR .*\((\d{0,2}[A-Z])\)$", fld)
    if m:
        return "S" if m.group(1) in SERIAL_DIS else m.group(1)
    if fld == "QR veri":
        return "?" if f["expected"] == "DI + değer" else ("S" if f["found"] in SERIAL_DIS else f["found"])
    if fld.startswith("QR") and f.get("cat") == "QR veri yapısı":
        return STRUCT
    if "uyuşmuyor" in f["msg"] and f["found"] != "-":
        return _HR_DI.get(fld.split(" – ")[0])
    return None


def audit(r):
    """Etiketin QR içerik tablosu ve denetim doğruluğu.

    rows: [{di, name, value, state (ok/warn/err), expected, msg}], checks: [(ad, state)] (QR içeriği dışındaki kontroller),
    passed / total / pct: hatasız kontrol oranı. Kontrol = QR yapısı + QR'daki (ve eksik) her veri elemanı + diğer kontrol grupları.
    Uyarılar geçmiş sayılır; pct yalnız hiç hata yoksa 100 olur. QR okunamadıysa 0.
    """
    if not r.get("payload"):
        return {"rows": [], "checks": [("QR okuma", "err")], "passed": 0, "total": 1, "pct": 0}
    rows = [{"di": "", "name": "QR yapısı", "value": readable(r["payload"][:7]) + " … " + readable(r["payload"][-2:]), "f": []}]
    for di, val in parse_payload(r["payload"])[0]:
        name = "Seri No" if di in SERIAL_DIS else ("Tanınmayan veri" if di == "?" else DI_NAMES.get(di, "Desteklenmeyen DI"))
        rows.append({"di": di, "name": name, "value": val, "f": []})
    rest = []
    for f in r["findings"]:
        di = _finding_di(f)
        if di is None:
            rest.append(f)
        elif di == STRUCT:
            rows[0]["f"].append(f)
        else:
            hit = [x for x in rows[1:] if (x["di"] in SERIAL_DIS if di == "S" else x["di"] == di)]
            if di == "?":
                hit = [x for x in hit if x["value"][:20] == f["found"]] or hit
            if not hit:
                hit = [{"di": di, "name": "Seri No" if di == "S" else DI_NAMES.get(di, di), "value": None, "f": []}]
                rows += hit
            hit[-1 if "birden fazla" in f["msg"] else 0]["f"].append(f)
    for x in rows:
        fs = sorted(x.pop("f"), key=lambda f: f["sev"] != HATA)
        x["state"] = "ok" if not fs else ("err" if fs[0]["sev"] == HATA else "warn")
        x["expected"] = "\n".join(dict.fromkeys(str(f["expected"]) for f in fs if f["expected"] and "uyuşmuyor" not in f["msg"]))
        x["msg"] = "\n".join(dict.fromkeys(f["msg"] + (" (etikette: %s)" % f["found"] if "uyuşmuyor" in f["msg"] else "") for f in fs))
    checks = []
    for c in CATEGORIES[1:]:
        if c == "Okunur yazılar" and not r.get("hr_checked"):
            continue
        fs = [f for f in rest if f.get("cat") == c]
        checks.append((c, "err" if any(f["sev"] == HATA for f in fs) else ("warn" if fs else "ok")))
    states = [x["state"] for x in rows] + [s for _, s in checks]
    passed = sum(1 for s in states if s != "err")
    return {"rows": rows, "checks": checks, "passed": passed, "total": len(states), "pct": 100 * passed // len(states)}


def accuracy(results):
    """Birden çok etiketin toplam doğruluğu (%)."""
    a = [r["audit"] for r in results]
    total = sum(x["total"] for x in a)
    return 100 * sum(x["passed"] for x in a) // total if total else 0


# ---------------------------------------------------------------- işaretleme
def _font(size):
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, "sansBold.ttf"), size)
    except OSError:
        return ImageFont.load_default()


def annotate(r):
    src = r.get("_rgb")
    if src is None:
        return None
    h0, w0 = src.shape[:2]
    x0, y0, x1, y1 = r.get("rect") or [0, 0, w0, h0]
    W, H = x1 - x0, y1 - y0
    im = Image.fromarray(src[y0:y1, x0:x1]).convert("RGBA")
    th = max(2, round(W / 450))
    rad = max(14, round(W / 70))
    font = _font(round(rad * 1.1))
    placed = []
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    boxes = []
    for f in r["findings"]:
        if not f.get("box"):
            continue
        col = (230, 0, 0) if f["sev"] == HATA else (255, 140, 0)
        a, b, cc, d = [round(v) for v in f["box"]]
        a, b = max(0, a), max(0, b)
        cc = min(W - 1, max(cc, a + 4))
        d = min(H - 1, max(d, b + 4))
        od.rectangle([a, b, cc, d], fill=col + (31,))
        boxes.append((f, col, a, b, cc, d))
    im = Image.alpha_composite(im, overlay)
    dr = ImageDraw.Draw(im)
    for f, col, a, b, cc, d in boxes:
        dr.rectangle([a, b, cc, d], outline=col, width=th)
        cx, cy = a + rad, b + rad
        while any(abs(cx - px) < 2 * rad and abs(cy - py) < 2 * rad for px, py in placed):
            cx += 2 * rad + 2
            if cx > W - rad:
                cx = a + rad
                cy += 2 * rad + 2
        placed.append((cx, cy))
        dr.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col, outline=(255, 255, 255), width=max(1, th // 2))
        dr.text((cx, cy + 1), str(f["no"]), fill=(255, 255, 255), font=font, anchor="mm")
    return im.convert("RGB")


# ---------------------------------------------------------------- PDF rapor
def build_report(results, opts, files) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    setup_fonts()
    try:
        from reportlab.pdfbase import pdfmetrics
        pdfmetrics.getFont("LS")
        FN, FNB = "LS", "LS-Bold"
    except Exception:
        FN, FNB = "Helvetica", "Helvetica-Bold"
    RED, ORANGE, GREEN = colors.Color(192 / 255, 0, 0), colors.Color(224 / 255, 112 / 255, 0), colors.Color(46 / 255, 125 / 255, 50 / 255)
    stamp = _dt.datetime.now().strftime("%d.%m.%Y %H:%M:%S")

    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._saved)
            for st in self._saved:
                self.__dict__.update(st)
                self.setFont(FN, 7)
                self.setFillColor(colors.Color(130 / 255, 130 / 255, 130 / 255))
                self.drawString(15 * mm, 8 * mm, "GTL Etiket Denetleyici – BAO-1122-L denetim raporu – %s" % stamp)
                self.drawRightString(195 * mm, 8 * mm, "Sayfa %d / %d" % (self._pageNumber, n))
                super().showPage()
            super().save()

    def ps(size, bold=False, color=colors.black, lead=None, font=None):
        return ParagraphStyle("p", fontName=font or (FNB if bold else FN), fontSize=size, leading=lead or size * 1.25, textColor=color)

    def P(t, st):
        return Paragraph(escape(str(t)).replace("\n", "<br/>"), st)

    cell = ps(7.5)
    cell_s = ps(7)
    GRAY, LINE = colors.Color(64 / 255, 64 / 255, 64 / 255), colors.Color(0.8, 0.8, 0.8)
    TINT = {"err": colors.Color(253 / 255, 232 / 255, 232 / 255), "warn": colors.Color(1, 243 / 255, 221 / 255)}
    RESULT = {"ok": ("GEÇTİ", GREEN), "warn": ("UYARI", ORANGE), "err": ("KALDI", RED)}

    def grid(head, rows, widths, tints=()):
        t = Table([[P(h, ps(7, True, colors.white)) for h in head]] + rows, colWidths=[w * mm for w in widths], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GRAY), ("GRID", (0, 0), (-1, -1), 0.3, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 1.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4)]
                              + [("BACKGROUND", (0, i), (-1, i), TINT[s]) for i, s in enumerate(tints, start=1) if s in TINT]))
        return t

    def qr_value(x):
        return "(QR'da yok)" if x["value"] is None else (x["value"] or "(boş)")

    mono = ps(7.5)  # Courier Türkçe harfleri (QR'daki hatalı Ş/İ, "(boş)") basamaz
    mono_bad = ps(7.5, True, RED)
    pct_all = accuracy(results)
    story = []
    n_bad = sum(1 for r in results if not r["ok"])
    story.append(P("GTL Etiket Denetim Raporu", ps(17, True)))
    story.append(Spacer(1, 2 * mm))
    std = STANDARDS[opts["std"]]["name"] if opts["std"] in STANDARDS else "Otomatik (ölçü/orana göre)"
    story.append(P("Şartname: Ford BAO-1122-L Shipping Parts / Identification Label Standard (Global), GIS 25.01 – Temmuz 2026\n"
                   "Tarih: %s   |   Etiket standardı: %s   |   Sevkiyat bölgesi: %s\nDosyalar: %s"
                   % (stamp, std, REGION_NAMES.get(opts.get("region"), "Otomatik (QR verisinden)"), ", ".join(os.path.basename(f) for f in files)), ps(8.5)))
    story.append(Spacer(1, 3 * mm))
    ok = n_bad == 0 and bool(results)
    banner = Table([[P(("TÜM ETİKETLER UYGUN" if ok else "%d / %d ETİKET UYGUN DEĞİL" % (n_bad, len(results))) + "   –   DOĞRULUK %%%d" % pct_all, ps(13, True, colors.white))]], colWidths=[186 * mm], rowHeights=[11 * mm])
    banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREEN if ok else RED), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm)]))
    story.append(banner)
    story.append(Spacer(1, 3 * mm))
    story.append(P("Toplam %d etiket, %d hata, %d uyarı." % (len(results), sum(r["nErr"] for r in results), sum(r["nWarn"] for r in results)), ps(9)))
    story.append(P("Doğruluk = hatasız geçen kontrol / toplam kontrol. Kontroller: QR yapısı, QR'daki her veri elemanı (eksik olanlar dahil), seri numarası, "
                   "barkodlar, okunur yazılar, ölçü ve yerleşim, dosya. Uyarılar geçmiş sayılır; QR okunamazsa doğruluk %0'dır.", ps(7.5)))
    story.append(Spacer(1, 2 * mm))
    head = ["#", "Dosya / Sayfa", "Part", "Seri No", "Ölçü / Standart", "Hata", "Uyarı", "Doğruluk", "Sonuç"]
    rows = [[P(h, ps(7.5, True, colors.white)) for h in head]]
    for i, r in enumerate(results, start=1):
        sz = ("%.1f × %.1f mm\n" % tuple(r["size_mm"])) if r.get("size_mm") else ""
        stdn = STANDARDS[r["std"]]["name"].split(" (")[0] if r.get("std") in STANDARDS else "-"
        rows.append([P(i, cell), P("%s s.%s #%s" % (r["source"], r["page"], r["index"]), cell), P(r["fields"].get("part", ""), cell),
                     P(r["fields"].get("serial", ""), cell), P(sz + stdn, cell), P(r["nErr"], cell), P(r["nWarn"], cell),
                     P("%%%d" % r["audit"]["pct"], ps(7.5, True, GREEN if r["ok"] else RED)),
                     P("UYGUN" if r["ok"] else "UYGUN DEĞİL", ps(7.5, True, GREEN if r["ok"] else RED))])
    t = Table(rows, colWidths=[8 * mm, 44 * mm, 28 * mm, 23 * mm, 33 * mm, 10 * mm, 12 * mm, 16 * mm, 20 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.Color(64 / 255, 64 / 255, 64 / 255)), ("GRID", (0, 0), (-1, -1), 0.3, colors.Color(0.8, 0.8, 0.8)),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
    story.append(t)
    story.append(Spacer(1, 5 * mm))
    story.append(P("Kontrolü geçmeyen QR içerikleri", ps(11, True)))
    story.append(Spacer(1, 1.5 * mm))
    bad = []
    for i, r in enumerate(results, start=1):
        where = "%s s.%s #%s" % (r["source"], r["page"], r["index"])
        if not r.get("payload"):
            bad.append([P(i, cell_s), P(where, cell_s), "", P("QR", cell_s), P("(QR okunamadı)", mono_bad), "", P("\n".join(f["msg"] for f in r["findings"][:3]), cell_s)])
        bad += [[P(i, cell_s), P(where, cell_s), P(x["di"], ps(7, True)), P(x["name"], cell_s), P(qr_value(x), mono_bad), P(x["expected"], cell_s), P(x["msg"], cell_s)]
                for x in r["audit"]["rows"] if x["state"] == "err"]
    if bad:
        story.append(grid(["#", "Dosya / Sayfa", "DI", "Alan", "QR içeriği", "Beklenen", "Neden"], bad, [8, 34, 9, 25, 38, 28, 44]))
    else:
        story.append(P("Yok: tüm etiketlerde QR içeriğinin tamamı kontrolden geçti.", ps(8.5, True, GREEN)))
    story.append(Spacer(1, 4 * mm))
    story.append(P("İşaretler: kırmızı kutu = HATA (şartnameye aykırı), turuncu kutu = UYARI (kontrol edilmeli). Numaralar ilgili etiketin bulgu tablosundaki sıra numarasıdır.", ps(7.5)))
    for i, r in enumerate(results, start=1):
        story.append(PageBreak())
        story.append(P("Etiket %d – %s, sayfa %s, #%s   [%s]" % (i, r["source"], r["page"], r["index"], "UYGUN" if r["ok"] else "UYGUN DEĞİL"), ps(12, True, GREEN if r["ok"] else RED)))
        au = r["audit"]
        story.append(P("Doğruluk: %%%d  (%d / %d kontrol geçti)" % (au["pct"], au["passed"], au["total"]), ps(10, True, GREEN if r["ok"] else RED)))
        meta = "   |   ".join(x for x in [
            "Standart: " + STANDARDS[r["std"]]["name"] if r.get("std") in STANDARDS else "",
            "Ölçülen: %.1f × %.1f mm" % tuple(r["size_mm"]) if r.get("size_mm") else "",
            "Çözünürlük: %d dpi (%s)" % (round(r["ppi"]), r["ppiSrc"]) if r.get("ppi") else ""] if x)
        story.append(P(meta, ps(7.5)))
        story.append(Spacer(1, 2 * mm))
        if r.get("annot") is not None:
            im = r["annot"]
            sc = min(1, 1800 / im.width)
            im2 = im.resize((max(1, round(im.width * sc)), max(1, round(im.height * sc))), Image.LANCZOS) if sc < 1 else im
            b = io.BytesIO()
            im2.save(b, "JPEG", quality=88)
            b.seek(0)
            dw = 186 * mm
            dh = dw * im2.height / im2.width
            if dh > 120 * mm:
                dh = 120 * mm
                dw = dh * im2.width / im2.height
            story.append(RLImage(b, width=dw, height=dh))
            story.append(Spacer(1, 3 * mm))
        if au["rows"]:
            story.append(P("QR içeriği", ps(9, True)))
            story.append(Spacer(1, 1 * mm))
            qrows, tints = [], []
            for x in au["rows"]:
                word, col = RESULT[x["state"]]
                qrows.append([P(x["di"], ps(7, True)), P(x["name"], cell_s), P(qr_value(x), mono_bad if x["state"] == "err" else mono),
                              P(word, ps(7, True, col)), P(x["expected"], cell_s), P(x["msg"], cell_s)])
                tints.append(x["state"])
            story.append(grid(["DI", "Alan", "QR içeriği", "Sonuç", "Beklenen", "Açıklama"], qrows, [10, 32, 48, 15, 30, 51], tints))
            story.append(Spacer(1, 1.5 * mm))
            story.append(P("Diğer kontroller:  " + "   |   ".join("%s: %s" % (c, RESULT[s][0]) for c, s in au["checks"]), ps(7.5)))
            story.append(Spacer(1, 2 * mm))
        if r.get("payload"):
            story.append(P("QR verisi: " + readable(r["payload"]), ps(6.5, lead=8)))
            story.append(Spacer(1, 2 * mm))
        head = ["No", "Seviye", "Alan", "Şartname", "Açıklama", "Beklenen", "Bulunan"]
        rows = [[P(h, ps(7, True, colors.white)) for h in head]]
        if r["findings"]:
            for f in r["findings"]:
                col = RED if f["sev"] == HATA else ORANGE
                rows.append([P(f["no"], ps(7, True, col)), P(f["sev"], ps(7, True, col)), P(f["field"], cell_s), P(f["ref"], cell_s),
                             P(f["msg"], cell_s), P(f["expected"], cell_s), P(f["found"], cell_s)])
        else:
            rows.append(["", "", "", "", P("Bulgu yok – etiket denetlenen kurallara uygun.", ps(7, True, GREEN)), "", ""])
        t = Table(rows, colWidths=[9 * mm, 15 * mm, 30 * mm, 20 * mm, 58 * mm, 27 * mm, 27 * mm], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.Color(64 / 255, 64 / 255, 64 / 255)), ("GRID", (0, 0), (-1, -1), 0.3, colors.Color(0.8, 0.8, 0.8)),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4)]))
        story.append(t)
        story.append(Spacer(1, 3 * mm))
        for x in r["infos"]:
            story.append(P("Bilgi: " + x, ps(7, color=colors.Color(80 / 255, 80 / 255, 80 / 255))))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
                            title="GTL Etiket Denetim Raporu")
    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()
