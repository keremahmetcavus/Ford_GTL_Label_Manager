"""Excel şablon ve anaveri içe/dışa aktarma (openpyxl)."""
from __future__ import annotations

import io


from .core import (FBK, FIELD_GROUP, FIELDS, GROUP_BY_CODE, GROUP_TITLE, HEADER_LOOKUP, LINK_KEYS, MASTER, norm_header,
                   parse_bool_safe, to_text)


def _fill(hex_color):
    from openpyxl.styles import PatternFill
    return PatternFill("solid", fgColor=hex_color.lstrip("#").upper())


def template_workbook(rows, master) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Labels"
    i = 0
    while i < len(FIELDS):
        j = i
        while j + 1 < len(FIELDS) and FIELDS[j + 1].group == FIELDS[i].group:
            j += 1
        g = GROUP_BY_CODE[FIELDS[i].group]
        ws.cell(row=1, column=i + 1, value=GROUP_TITLE[FIELDS[i].group])
        if j > i:
            ws.merge_cells(start_row=1, start_column=i + 1, end_row=1, end_column=j + 1)
        for c in range(i, j + 1):
            ws.cell(row=1, column=c + 1).fill = _fill(g[2])
        ws.cell(row=1, column=i + 1).font = Font(bold=True)
        i = j + 1
    for c, f in enumerate(FIELDS, start=1):
        cell = ws.cell(row=2, column=c, value=f.header)
        cell.fill = _fill(GROUP_BY_CODE[f.group][2])
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[get_column_letter(c)].width = max(12, min(30, len(f.header) + 4))
    for r, row in enumerate(rows or [], start=3):
        for c, f in enumerate(FIELDS, start=1):
            v = ("TRUE" if parse_bool_safe(row.get(f.key)) else "FALSE") if f.ftype == "BOOL" else to_text(row.get(f.key))
            ws.cell(row=r, column=c, value=v).number_format = "@"
    ws.freeze_panes = "A3"

    lists = [f for f in FIELDS if f.combo or f.ftype in ("LIST", "BOOL")]
    cols = []
    for f in lists:
        if f.ftype == "LIST":
            cols.append(list(f.choices))
        elif f.ftype == "BOOL":
            cols.append(["TRUE", "FALSE"])
        else:
            g = FIELD_GROUP[f.key]
            cols.append(sorted({str(r.get(f.key)) for r in master[g].values() if r.get(f.key)}))
    wl = wb.create_sheet("Lists")
    wl.append([f.header for f in lists])
    for r in range(max([0] + [len(c) for c in cols])):
        wl.append([c[r] if r < len(c) else None for c in cols])

    sp = wb.create_sheet("Spec")
    sp.append(["Grup", "Column", "Block", "Mandatory (dolu)", "Column required", "DI", "Max Char", "Type", "LPB", "Font Size", "Height (in)", "Açıklama"])
    for f in FIELDS:
        sp.append([GROUP_TITLE[f.group], f.header, f.block, "X" if f.mandatory else "", "X" if f.colReq else "", f.di,
                   f.maxLen or "", f.ftype, f.lpb, f.font, f.height, f.desc])
    sp.append([])
    sp.append(["Genel kurallar (BAO-1122-L): sadece İngilizce karakter; % / $ + yasak; Part/Container etikette tire, barkodda boşluk;"])
    sp.append(["Quantity / Gross Weight baştaki sıfırsız tam sayı; tarih DDMMMYYYY; Kutu Etiketi TRUE = kutu etiketi; Serial Number boşsa otomatik."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sheet_rows(ws):
    return [list(r) for r in ws.iter_rows(values_only=True)]


def read_template(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ws = wb["Labels"] if "Labels" in wb.sheetnames else wb[wb.sheetnames[0]]
    aoa = _sheet_rows(ws)
    fatal, warns = [], []
    hr, colmap = -1, {}
    # Başlık satırı: en çok kolon adı tanınan satır (üstteki grup satırı da "Supplier / Customer / Part" içerir)
    cand = [[HEADER_LOOKUP.get(norm_header(v)) for v in (row or [])] for row in aoa[:15]]
    best = max(range(len(cand)), key=lambda r: len({k for k in cand[r] if k}), default=-1)
    if best >= 0 and len({k for k in cand[best] if k}) >= 3:
        hr = best
        for c, v in enumerate(aoa[hr] or []):
            k = cand[hr][c]
            if k:
                if k in colmap.values():
                    warns.append("'%s' kolonu birden fazla, ilki kullanıldı" % v)
                else:
                    colmap[c] = k
            elif v is not None and v != "":
                warns.append("Tanınmayan kolon yok sayıldı: '%s'" % v)
    if hr < 0:
        return [], ["Başlık satırı bulunamadı. Uygulamadan indirilen şablonu kullanın."], warns
    present = set(colmap.values())
    for f in FIELDS:
        if f.colReq and f.key not in present:
            fatal.append("Zorunlu kolon eksik: '%s' (blok %s)" % (f.header, f.block or "-"))
    rows = []
    for r in range(hr + 1, len(aoa)):
        line = aoa[r] or []
        raw = {k: (line[c] if c < len(line) else None) for c, k in colmap.items()}
        if all(v is None or str(v).strip() == "" for v in raw.values()):
            continue
        rows.append((r + 1, raw))
    return rows, fatal, warns


def export_master(master, links=()) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for g, m in MASTER.items():
        ws = wb.create_sheet(m["title"] + "s")
        ws.append([FBK[k].header for k in m["keys"]])
        for r in master[g].values():
            ws.append([r.get(k, "") for k in m["keys"]])
        for c in range(1, len(m["keys"]) + 1):
            ws.column_dimensions[get_column_letter(c)].width = 24
            ws.cell(row=1, column=c).font = Font(bold=True)
            ws.cell(row=1, column=c).fill = _fill(GROUP_BY_CODE[g][2])
    ws = wb.create_sheet("Links")  # tedarikçi – müşteri – parça eşleştirmeleri
    ws.append([FBK[k].header for k in LINK_KEYS])
    for x in links:
        ws.append(list(x))
    for c in range(1, 4):
        ws.column_dimensions[get_column_letter(c)].width = 24
        ws.cell(row=1, column=c).font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def read_master(path):
    from openpyxl import load_workbook
    """[(grup, satır_no, raw)] ve hata listesi döndürür."""
    wb = load_workbook(path, data_only=True)
    out, bad = [], []
    for g, m in list(MASTER.items()) + [("LNK", {"title": "Link", "keys": LINK_KEYS})]:
        name = next((s for s in wb.sheetnames if s.lower().startswith(m["title"].lower())), None)
        if not name:
            continue
        aoa = _sheet_rows(wb[name])
        hdr = [HEADER_LOOKUP.get(norm_header(v)) for v in (aoa[0] if aoa else [])]
        if m["keys"][0] not in hdr:
            bad.append("'%s' sayfasında '%s' kolonu yok" % (name, FBK[m["keys"][0]].header))
            continue
        for r in range(1, len(aoa)):
            line = aoa[r] or []
            raw = {k: (line[c] if c < len(line) else None) for c, k in enumerate(hdr) if k in m["keys"]}
            if all(v is None or str(v).strip() == "" for v in raw.values()):
                continue
            out.append((g, r + 1, raw))
    return out, bad
