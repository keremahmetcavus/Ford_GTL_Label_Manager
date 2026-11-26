"""Etiket Oluştur sayfası – grid, canlı önizleme, şartname kontrol listesi, PDF / yükleme listesi / sertifika paketi."""
from __future__ import annotations

import datetime as _dt
import os
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QCompleter, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QSplitter, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import excel
from .core import (FBK, FIELD_GROUP, FIELDS, FORBIDDEN, GROUP_BY_CODE, GROUP_TITLE, KEY_GROUP, MASTER, NAME_GROUP, REGIONS,
                   build_load_list, build_pdf, certification_filename, fmt_hr, geometry, label_pdf, label_preview_png,
                   norm_to_cell, parse_bool_safe, qr_payload, readable, region_d1, split_segs, to_text, today, validate_row)
from .ui_common import (SETTINGS, Busy, ask, check_list, dialog, esc, info, open_dialog, open_path, pixmap_from_png,
                        report_table, save_dialog, scroll_of, toast, write_file)
from .ui_theme import C, Card, CheckRow, PageHeader, PillBar, ScaledImage, StepBar, button, kpi_row

COLS = {f.key: i for i, f in enumerate(FIELDS)}
CHECKS = [("mand", "Zorunlu alanlar"), ("fmt", "Parça, miktar ve container formatı"), ("di", "Seri no ve etiket tipi (DI)"),
          ("d1", "D1 bölge alanı (ASN / Line Feed)"), ("chr", "Karakter ve uzunluk kuralları")]


def check_cat(k, msg):
    if "Zorunlu" in msg:
        return "mand"
    if k in ("serial_di", "label_type", "serial", "copies", "license_plate"):
        return "di"
    if k in ("delivery_doc", "line_feed"):
        return "d1"
    if k in ("part", "container", "quantity", "gross_weight", "supplier", "cust_code", "customer", "label_date", "exp_date", "cash_date"):
        return "fmt"
    return "chr"


def blank_row():
    return {f.key: (fmt_hr(today()) if f.key == "label_date" else (False if f.ftype == "BOOL" else f.default)) for f in FIELDS}


def row_empty(raw):
    return not any(f.ftype not in ("BOOL", "LIST", "INT") and f.key != "label_date" and str(raw.get(f.key) if raw.get(f.key) is not None else "").strip()
                   for f in FIELDS)


def err_list_html(lst):
    items = []
    for i, e in lst[:15]:
        items.append("<li><b>Satır %d:</b> %s</li>" % (i + 1, "; ".join("%s – %s" % (esc(FBK[k].header), esc(m)) for k, m in e.items())))
    return "<ul>%s</ul>" % "".join(items)


class GridDelegate(QStyledItemDelegate):
    def __init__(self, page):
        super().__init__(page.grid)
        self.page = page

    def createEditor(self, parent, option, index):
        f = FIELDS[index.column()]
        if f.ftype == "BOOL":
            return None
        if f.ftype == "LIST":
            cb = QComboBox(parent)
            cb.addItems([""] + f.choices)
            return cb
        ed = QLineEdit(parent)
        ed.textEdited.connect(lambda t, ed=ed: self._upper(ed, t))
        if f.combo:
            comp = QCompleter(self.page.completion_values(f.key), ed)
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
            ed.setCompleter(comp)
        return ed

    @staticmethod
    def _upper(ed, t):
        if t != t.upper():
            pos = ed.cursorPosition()
            ed.setText(t.upper())
            ed.setCursorPosition(pos)

    def setEditorData(self, editor, index):
        v = index.data(Qt.EditRole) or ""
        if isinstance(editor, QComboBox):
            editor.setCurrentIndex(max(0, editor.findText(v)))
        else:
            editor.setText(v)

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText() if isinstance(editor, QComboBox) else editor.text().upper(), Qt.EditRole)


class Grid(QTableWidget):
    def __init__(self, page):
        super().__init__(0, len(FIELDS))
        self.page = page

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Paste):
            self.page.paste(QGuiApplication.clipboard().text())
            return
        if e.matches(QKeySequence.Copy):
            self.page.copy_selection()
            return
        if e.key() == Qt.Key_Delete and self.state() != QAbstractItemView.EditingState:
            self.page.clear_selected_cells()
            return
        super().keyPressEvent(e)


class LabelsPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        self.rows: list[dict] = [blank_row()]
        self._updating = False
        self._printed = False
        self._draft_timer = QTimer(self, singleShot=True, timeout=lambda: self.store.save_draft(self.rows))
        self._prev_timer = QTimer(self, singleShot=True, timeout=self.update_preview)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        self.region = QComboBox()
        for k, (name, d1, size) in REGIONS.items():
            self.region.addItem("%s  •  D1: %s  •  %s" % (name, "ASN (N)" if d1 == "N" else "Line Feed (20L)", size.replace("x", "×")), k)
        self.region.setCurrentIndex(max(0, self.region.findData(self.store.settings.get("region", "EU"))))
        self.region.setToolTip("Sevkiyat bölgesi: D1 bloğu (ASN / Line Feed Loc 2) ve otomatik etiket boyutu buna göre belirlenir")
        self.region.currentIndexChanged.connect(self.on_region)
        lay.addWidget(PageHeader("Etiket Oluşturma", "Ford GTL (BAO-1122-L, 2026) etiketlerini hazırlayın, şartnameye göre doğrulayın ve PDF olarak çıkarın.",
                                 [self.region, button("Şablon İndir", "download", slot=self.export_template),
                                  button("Şablon Yükle", "upload", outline=True, slot=self.import_template),
                                  button("Satır Ekle", "add", primary=True, slot=self.add_row)]))
        kw, self.kpi = kpi_row([("rows", "tag", C["primary"], C["info_bg"], "Toplam Satır"), ("labels", "print", C["warn"], C["warn_bg"], "Basılacak Etiket"),
                                ("ok", "checkcircle", C["ok"], C["ok_bg"], "Uygun Satır"), ("err", "warn", C["err"], C["err_bg"], "Hatalı Satır")])
        lay.addWidget(kw)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(14)
        self.pills = PillBar([("all", "Tümü"), ("ok", "Uygun"), ("warn", "Uyarılı"), ("err", "Hatalı")])
        self.pills.changed.connect(lambda _: self.apply_filter())
        tools = [button("", "copy", slot=self.dup_rows), button("", "delete", slot=self.del_rows), button("", "clear", slot=self.clear_rows),
                 button("Doğrula", "checkcircle", slot=self.validate_all)]
        for b, tip in zip(tools, ("Seçili satırları kopyala", "Seçili satırları sil", "Tüm satırları temizle", "Tüm satırları doğrula")):
            b.setToolTip(tip)
        left = Card("Etiket Listesi", "list", tools, pad=0)
        pw = QWidget()
        pl = QHBoxLayout(pw)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.addWidget(self.pills)
        left.bl.addWidget(pw)
        self.grid = Grid(self)
        self.grid.setItemDelegate(GridDelegate(self))
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed | QAbstractItemView.SelectedClicked)
        for c, f in enumerate(FIELDS):
            h = QTableWidgetItem(f.header + (" *" if f.mandatory else ""))
            h.setToolTip("%s — %s\n%s\nBlok: %s  DI: %s  Maks: %s  Tip: %s" % (f.header, GROUP_TITLE[f.group], f.desc, f.block or "-", f.di or "-", f.maxLen or "-", f.ftype))
            h.setBackground(QColor(GROUP_BY_CODE[f.group][3]))
            self.grid.setHorizontalHeaderItem(c, h)
            self.grid.setColumnWidth(c, 175 if f.key in ("part", "description", "supplier_name", "customer") else (95 if f.ftype == "BOOL" else 120))
        self.grid.verticalHeader().setDefaultSectionSize(34)
        self.grid.itemChanged.connect(self.on_item_changed)
        self.grid.currentCellChanged.connect(lambda r, c, pr, pc: self.row_focus(r))
        left.bl.addWidget(self.grid, 1)
        self.status = QLabel()
        self.status.setObjectName("hint")
        self.status.setWordWrap(True)
        self.status.setContentsMargins(14, 6, 14, 10)
        self.status.setText("* zorunlu • Supplier / Cust. Code / Part seçince anaveriden dolar (yazarak arayın) • Excel'den Ctrl+V ile yapıştırın • "
                            "satır numarasından seçin (Ctrl ile çoklu) • Del: seçili hücreleri temizler")
        left.bl.addWidget(self.status)
        split.addWidget(left)

        right = Card("Etiket Önizleme & Kontrol", "eye", [button("", "image", slot=self.preview)], pad=14)
        right.head_layout.itemAt(right.head_layout.count() - 1).widget().setToolTip("Büyük önizleme (seçili satırlar)")
        inner = QWidget()
        inner.setObjectName("prevInner")
        inner.setStyleSheet("#prevInner{background:transparent;}")
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 4, 0)
        self.prev_img = ScaledImage()
        il.addWidget(self.prev_img)
        self.prev_cap = QLabel()
        self.prev_cap.setObjectName("hint")
        il.addWidget(self.prev_cap)
        self.checks = {}
        for k, t in CHECKS:
            r = CheckRow(t)
            self.checks[k] = r
            il.addWidget(r)
        self.rowmsg = QLabel()
        self.rowmsg.setWordWrap(True)
        self.rowmsg.setStyleSheet("color:%s;font-size:12px;" % C["err"])
        il.addWidget(self.rowmsg)
        self.payload = QLabel()
        self.payload.setWordWrap(True)
        self.payload.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.payload.setStyleSheet("font-family:Consolas;font-size:11px;color:#33415c;background:#f5f7fb;border-radius:6px;padding:6px;")
        il.addWidget(self.payload)
        il.addStretch(1)
        right.bl.addWidget(scroll_of(inner), 1)
        foot = QHBoxLayout()
        self.score = QLabel()
        self.score.setStyleSheet("font-size:15px;font-weight:700;color:%s;" % C["title"])
        foot.addWidget(self.score, 1)
        right.bl.addLayout(foot)
        btns = QHBoxLayout()
        btns.addWidget(button("Yükleme Listesi", "list", slot=self.load_list))
        btns.addWidget(button("Sertifika Paketi", "certificate", slot=self.cert_package))
        right.bl.addLayout(btns)
        right.bl.addWidget(button("ETİKET ÇIKAR (PDF)", "print", primary=True, slot=self.print_labels))
        right.setMinimumWidth(400)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 430])
        lay.addWidget(split, 1)
        self.steps = StepBar(["Bilgi Girişi", "Doğrulama", "Etiket Çıkarma", "Kayıt"])
        lay.addWidget(self.steps)

        draft = self.store.load_draft()
        if draft:
            self.rows = [dict(blank_row(), **r) for r in draft]
        self.render()

    # ------------------------------------------------------------ yardımcılar
    @property
    def reg(self):
        return self.store.settings.get("region", "EU")

    def validate(self, raw):
        return validate_row(raw, self.reg)

    def on_region(self):
        s = dict(self.store.settings, region=self.region.currentData())
        self.store.save_settings(s)
        self.render()
        toast("Sevkiyat bölgesi: %s" % REGIONS[s["region"]][0])

    def sync_region(self):
        i = self.region.findData(self.reg)
        if i >= 0 and i != self.region.currentIndex():
            self.region.blockSignals(True)
            self.region.setCurrentIndex(i)
            self.region.blockSignals(False)
            self.render()

    def completion_values(self, key):
        g = FIELD_GROUP.get(key)
        return sorted({str(r.get(key)) for r in self.store.master[g].values() if r.get(key)}) if g else []

    def schedule_draft(self):
        self._printed = False
        self._draft_timer.start(2500)

    def render(self):
        self._updating = True
        self.grid.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            for c, f in enumerate(FIELDS):
                self.grid.setItem(i, c, self._make_item(f, r.get(f.key)))
        self._updating = False
        for i in range(len(self.rows)):
            self.paint_row(i)
        self.update_status()
        self.row_focus(self.grid.currentRow())

    def _make_item(self, f, v):
        it = QTableWidgetItem()
        if f.ftype == "BOOL":
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if parse_bool_safe(v) else Qt.Unchecked)
        else:
            it.setText(to_text(v))
        return it

    def set_cell(self, i, k, v):
        self.rows[i][k] = v
        f = FBK[k]
        it = self.grid.item(i, COLS[k])
        was = self._updating
        self._updating = True
        if it is None:
            self.grid.setItem(i, COLS[k], self._make_item(f, v))
        elif f.ftype == "BOOL":
            it.setCheckState(Qt.Checked if parse_bool_safe(v) else Qt.Unchecked)
        else:
            it.setText(to_text(v))
        self._updating = was

    def row_state(self, i):
        raw = self.rows[i]
        if row_empty(raw):
            return "empty"
        _, err, warn = self.validate(raw)
        return "err" if err else ("warn" if warn else "ok")

    def paint_row(self, i):
        raw = self.rows[i]
        _, err, warn = self.validate(raw)
        empty = row_empty(raw)
        self._updating = True
        for c, f in enumerate(FIELDS):
            it = self.grid.item(i, c)
            if it is None:
                continue
            if not empty and f.key in err:
                it.setBackground(QColor("#fde2e2"))
                it.setToolTip("HATA: " + err[f.key])
            elif not empty and f.key in warn:
                it.setBackground(QColor("#fff1d6"))
                it.setToolTip("UYARI: " + warn[f.key])
            else:
                it.setBackground(QColor("#ffffff"))
                it.setToolTip(f.desc)
        mark = "" if empty else ("✖ " if err else ("▲ " if warn else "✔ "))
        vh = QTableWidgetItem(mark + str(i + 1))
        vh.setForeground(QColor(C["err"] if err and not empty else (C["warn"] if warn and not empty else (C["ok"] if not empty else C["muted"]))))
        self.grid.setVerticalHeaderItem(i, vh)
        self._updating = False

    def update_status(self):
        counts = {"all": 0, "ok": 0, "warn": 0, "err": 0}
        labels = 0
        for i, r in enumerate(self.rows):
            st = self.row_state(i)
            if st == "empty":
                continue
            counts["all"] += 1
            counts[st] += 1
            n, _, _ = self.validate(r)
            labels += n.get("copies") or 1
        self.kpi["rows"].set_value(counts["all"])
        self.kpi["labels"].set_value(labels)
        self.kpi["ok"].set_value(counts["ok"] + counts["warn"])
        self.kpi["err"].set_value(counts["err"])
        self.pills.set_counts(counts)
        self.apply_filter()
        self.steps.set_active(3 if self._printed else (0 if not counts["all"] else (1 if counts["err"] else 2)))

    def apply_filter(self):
        k = self.pills.current
        for i in range(len(self.rows)):
            st = self.row_state(i)
            self.grid.setRowHidden(i, k != "all" and st != k and not (st == "empty" and k == "all"))

    def row_focus(self, i):
        if i < 0 or i >= len(self.rows):
            self.payload.setText("")
            self.rowmsg.setText("")
            for r in self.checks.values():
                r.set_state(None)
            self.score.setText("Önizleme için bir satır seçin")
            self.prev_img.set_pixmap(None)
            self.prev_cap.setText("")
            return
        norm, err, warn = self.validate(self.rows[i])
        empty = row_empty(self.rows[i])
        if not norm.get("serial"):
            norm["serial"] = "(otomatik)"
        self.payload.setText("QR: " + readable(qr_payload(norm)))
        cats = {}
        for k, m in err.items():
            cats.setdefault(check_cat(k, m), [0, 0])[0] += 1
        for k, m in warn.items():
            cats.setdefault(check_cat(k, m), [0, 0])[1] += 1
        ok = 0
        for k, row in self.checks.items():
            e, w = cats.get(k, [0, 0])
            if empty:
                row.set_state(None)
            elif e:
                row.set_state("err", "%d hata" % e)
            elif w:
                row.set_state("warn", "%d uyarı" % w)
                ok += 1
            else:
                row.set_state("ok")
                ok += 1
        self.score.setText("" if empty else "%d/%d kontrol başarılı" % (ok, len(CHECKS)))
        msgs = ["%s: %s" % (FBK[k].header, m) for k, m in err.items()] + ["(uyarı) %s: %s" % (FBK[k].header, m) for k, m in warn.items()]
        self.rowmsg.setText("" if empty else "\n".join(msgs[:8]))
        self._prev_timer.start(250)

    def update_preview(self):
        i = self.grid.currentRow()
        if i < 0 or i >= len(self.rows) or row_empty(self.rows[i]):
            self.prev_img.set_pixmap(None)
            self.prev_img.setText("<span style='color:#8a94a8'>Dolu bir satır seçildiğinde etiket burada görünür</span>")
            self.prev_cap.setText("")
            return
        n, _, _ = self.validate(self.rows[i])
        if not n.get("serial"):
            n["serial"] = str(self.store.peek_serial()).rjust(int(self.store.settings.get("serial_digits") or 9), "0")
        n["_payload"] = qr_payload(n)
        g = geometry(self.store.settings)["box" if n.get("half_size") else "full"]
        try:
            pm = pixmap_from_png(label_preview_png(n, self.store.settings, int(1100 / g["W"])))
        except Exception as e:
            self.prev_img.set_pixmap(None)
            self.prev_img.setText(esc(str(e)))
            return
        self.prev_img.set_pixmap(pm)
        self.prev_cap.setText("%s • %.1f × %.1f mm • %s" % ("Kutu etiketi" if n.get("half_size") else "Normal etiket", g["W"] * 25.4, g["H"] * 25.4,
                                                           n.get("label_type")))

    def autofill(self, i, k):
        raw = self.rows[i]
        txt = str(raw.get(k) if raw.get(k) is not None else "").strip().upper()
        if k in KEY_GROUP:
            g = KEY_GROUP[k]
            key = txt
            if k == "part":
                segs = split_segs(txt)
                if segs and not FORBIDDEN.search(txt):
                    key = "-".join(segs)
                    self.set_cell(i, k, key)
            rec = self.store.master[g].get(key) if key else None
            if rec:
                for f in MASTER[g]["keys"][1:]:
                    if rec.get(f) not in (None, ""):
                        self.set_cell(i, f, rec[f])
                toast("%s '%s' anaveriden dolduruldu" % (MASTER[g]["title"], key))
        elif k in NAME_GROUP and txt:
            g = NAME_GROUP[k]
            kf = MASTER[g]["keys"][0]
            if not str(raw.get(kf) or "").strip():
                hits = [r for r in self.store.master[g].values() if r.get(MASTER[g]["keys"][1]) == txt]
                if len(hits) == 1:
                    self.set_cell(i, kf, hits[0][kf])

    def on_item_changed(self, it: QTableWidgetItem):
        if self._updating:
            return
        i, c = it.row(), it.column()
        f = FIELDS[c]
        if f.ftype == "BOOL":
            v = it.checkState() == Qt.Checked
        else:
            v = it.text().upper()
            if v != it.text():
                self._updating = True
                it.setText(v)
                self._updating = False
        self.rows[i][f.key] = v
        self.autofill(i, f.key)
        self.paint_row(i)
        self.schedule_draft()
        self.update_status()
        self.row_focus(i)

    def selected_or_current(self):
        sm = self.grid.selectionModel()
        s = sorted(r for r in range(len(self.rows)) if sm.isRowSelected(r, self.grid.rootIndex()))
        if s:
            return s
        cur = self.grid.currentRow()
        return [cur] if 0 <= cur < len(self.rows) else []

    # ------------------------------------------------------------ pano
    def paste(self, text):
        if not text:
            return
        r0, c0 = max(0, self.grid.currentRow()), max(0, self.grid.currentColumn())
        lines = [l.split("\t") for l in re.sub(r"\n$", "", text.replace("\r", "")).split("\n")]
        while len(self.rows) < r0 + len(lines):
            self.rows.append(blank_row())
        for a, cells in enumerate(lines):
            for b, v in enumerate(cells):
                if c0 + b < len(FIELDS):
                    f = FIELDS[c0 + b]
                    self.rows[r0 + a][f.key] = parse_bool_safe(v) if f.ftype == "BOOL" else v.strip().upper()
        for a in range(len(lines)):
            for b in range(len(lines[a])):
                if c0 + b < len(FIELDS) and FIELDS[c0 + b].key in KEY_GROUP:
                    k = FIELDS[c0 + b].key
                    g = KEY_GROUP[k]
                    rec = self.store.master[g].get(str(self.rows[r0 + a].get(k) or ""))
                    if rec:
                        for f in MASTER[g]["keys"][1:]:
                            if rec.get(f) not in (None, "") and not str(self.rows[r0 + a].get(f) or "").strip():
                                self.rows[r0 + a][f] = rec[f]
        self.render()
        self.grid.setCurrentCell(r0, c0)
        self.schedule_draft()

    def copy_selection(self):
        idx = self.grid.selectedIndexes()
        if not idx:
            return
        rows = sorted({x.row() for x in idx})
        cols = sorted({x.column() for x in idx})
        out = []
        for r in rows:
            line = []
            for c in cols:
                f = FIELDS[c]
                v = self.rows[r].get(f.key)
                line.append(("TRUE" if parse_bool_safe(v) else "FALSE") if f.ftype == "BOOL" else to_text(v))
            out.append("\t".join(line))
        QGuiApplication.clipboard().setText("\n".join(out))

    def clear_selected_cells(self):
        touched = set()
        for x in self.grid.selectedIndexes():
            f = FIELDS[x.column()]
            self.set_cell(x.row(), f.key, False if f.ftype == "BOOL" else "")
            touched.add(x.row())
        for r in touched:
            self.paint_row(r)
        self.update_status()
        self.schedule_draft()

    # ------------------------------------------------------------ satır işlemleri
    def add_row(self):
        self.rows.append(blank_row())
        self.render()
        self.pills.select("all")
        self.grid.setCurrentCell(len(self.rows) - 1, COLS["supplier"])
        self.grid.setFocus()

    def dup_rows(self):
        s = self.selected_or_current()
        if not s:
            return toast("Önce bir satır seçin")
        for i in s:
            self.rows.append(dict(self.rows[i], serial=""))
        self.render()
        self.schedule_draft()

    def del_rows(self):
        s = self.selected_or_current()
        if not s:
            return toast("Önce bir satır seçin")
        self.rows = [r for i, r in enumerate(self.rows) if i not in s]
        if not self.rows:
            self.rows.append(blank_row())
        self.grid.clearSelection()
        self.render()
        self.schedule_draft()

    def clear_rows(self):
        if ask(self, "Temizle", "Tüm satırlar silinsin mi?"):
            self.rows = [blank_row()]
            self.render()
            self.schedule_draft()

    def collect(self, idx):
        items, bad = [], []
        for i in idx:
            if row_empty(self.rows[i]):
                continue
            norm, err, warn = self.validate(self.rows[i])
            if err:
                bad.append((i, err))
            items.append({"i": i, "norm": norm, "warn": warn})
        return items, bad

    def validate_all(self):
        for i in range(len(self.rows)):
            self.paint_row(i)
        self.update_status()
        _, bad = self.collect(range(len(self.rows)))
        if bad:
            self.pills.select("err")
            dialog(self, "Doğrulama", "<p>%d satırda hata var:</p>%s" % (len(bad), err_list_html(bad)), [("ok", "Tamam", True)], wide=True)
        else:
            info(self, "Doğrulama", "Tüm satırlar şartnameye uygun.")

    # ------------------------------------------------------------ anaveri kontrolü
    def master_check(self, items):
        recs, seen = [], set()
        for it in items:
            norm = it["norm"]
            for g, m in MASTER.items():
                key = norm.get(m["keys"][0])
                if not key or (g, key) in seen:
                    continue
                seen.add((g, key))
                data = {k: norm_to_cell(k, norm) for k in m["keys"]}
                old = self.store.master[g].get(key)
                if not old:
                    recs.append({"g": g, "key": key, "data": data, "diff": None})
                    continue
                diff = {k: (str(old.get(k) or ""), str(data[k])) for k in m["keys"][1:]
                        if str(data.get(k) or "") != "" and str(data[k]) != str(old.get(k) or "")}
                if diff:
                    recs.append({"g": g, "key": key, "data": dict(old, **{k: v[1] for k, v in diff.items()}), "diff": diff})
        if not recs:
            return
        n_new = sum(1 for r in recs if not r["diff"])
        n_diff = len(recs) - n_new
        msg = "<p>Basılan etiketlerde %s%s%s.<br>Anaveriye kaydedilsin mi? <small>İşaretli kayıtlar kaydedilir / güncellenir.</small></p>" % (
            "<b>%d kayıt anaveride yok</b> (yeni)" % n_new if n_new else "", " ve " if n_new and n_diff else "",
            "<b>%d kayıt anaveriyle eşleşmiyor</b> (farklı değer seçilmiş)" % n_diff if n_diff else "")
        lines = []
        for r in recs:
            if r["diff"]:
                det = "FARKLI: " + " | ".join("%s: %s → %s" % (FBK[k].header, o or "(boş)", v) for k, (o, v) in r["diff"].items())
            else:
                det = "YENİ: " + " | ".join("%s: %s" % (FBK[k].header, r["data"][k]) for k in MASTER[r["g"]]["keys"][1:] if r["data"].get(k))
            lines.append(("[%s] %s — %s" % (MASTER[r["g"]]["title"], r["key"], det), GROUP_BY_CODE[r["g"]][3]))
        lw = check_list(lines)
        if dialog(self, "Anaveriye kaydet", msg, [("no", "Kaydetme", False), ("yes", "Kaydet", True)], wide=True, widget=lw) != "yes":
            return
        sel = [(recs[n]["g"], recs[n]["data"]) for n in range(lw.count()) if lw.item(n).checkState() == Qt.Checked]
        if sel:
            self.store.save_master_many(sel)
        toast("%d kayıt anaveriye kaydedildi" % len(sel))

    # ------------------------------------------------------------ etiket çıkar
    def print_labels(self):
        items, bad = self.collect(range(len(self.rows)))
        if not items:
            return info(self, "Etiket çıkar", "Basılacak dolu satır yok.")
        if bad:
            self.pills.select("err")
            return dialog(self, "Etiket çıkarılamadı", "<p>Şartnameye uymayan %d satır var:</p>%s" % (len(bad), err_list_html(bad)), [("ok", "Tamam", True)], wide=True)
        seen, dups = {}, []
        for it in items:
            n = it["norm"]
            if n.get("serial"):
                k = n["serial_di"] + n["serial"]
                if k in seen:
                    dups.append("Satır %d ve %d: %s" % (seen[k] + 1, it["i"] + 1, k))
                seen[k] = it["i"]
        if dups:
            return info(self, "Seri numarası tekrar", "Seri numaraları benzersiz olmalı:<br>" + "<br>".join(map(esc, dups)))
        warns = [it for it in items if it["warn"]]
        if warns and dialog(self, "Uyarılar", "<p>Uyarı olan satırlar:</p>%s<p>Devam edilsin mi?</p>" % err_list_html([(w["i"], w["warn"]) for w in warns]),
                            [("no", "Vazgeç", False), ("yes", "Devam", True)], wide=True) != "yes":
            return
        self.master_check(items)
        manual = [it["norm"]["serial_di"] + it["norm"]["serial"] for it in items if it["norm"].get("serial")]
        if manual:
            used = self.store.serial_used(manual)
            if used and not ask(self, "Yeniden basım?", "Bu seri numaraları son 365 gün içinde basılmış (şartname: 365 gün içinde aynı müşteriye tekrar etmemeli):<br>"
                                + "<br>".join(map(esc, used)) + "<br><br>Yine de basılsın mı?"):
                return
        path = save_dialog(self, "GTL_Labels_%s.pdf" % _dt.datetime.now().strftime("%Y%m%d_%H%M%S"), "PDF (*.pdf)")
        if not path:
            return
        try:
            with Busy():
                need = sum(0 if it["norm"].get("serial") else it["norm"]["copies"] for it in items)
                auto = self.store.alloc_serials(need)
                labels, ai = [], 0
                for it in items:
                    for _ in range(it["norm"]["copies"]):
                        m = dict(it["norm"])
                        if not m.get("serial"):
                            m["serial"] = auto[ai]
                            ai += 1
                        m["_payload"] = qr_payload(m)
                        labels.append(m)
                pdf, notes, pages = build_pdf(labels, self.store.settings)
        except Exception as e:
            return info(self, "Hata", esc(str(e)))
        if not write_file(self, path, pdf):
            return
        self.store.add_job(labels, os.path.basename(path))
        self._printed = True
        self.update_status()
        n_full = sum(1 for n in labels if not n.get("half_size"))
        mode = "etiket boyutunda sayfa" if self.store.settings.get("page_mode") == "label" else "A4"
        msg = "%d etiket (%d normal, %d kutu etiketi) – %d sayfa (%s).<br>Seri: %s … %s" % (
            len(labels), n_full, len(labels) - n_full, pages, mode, esc(labels[0]["serial_di"] + labels[0]["serial"]), esc(labels[-1]["serial_di"] + labels[-1]["serial"]))
        if notes:
            msg += "<br><br><small>Sığdırma notları:<br>%s</small>" % "<br>".join(map(esc, notes[:6]))
        msg += "<br><br><b>Yazdırırken ölçek %100 / \"Gerçek boyut\" seçin.</b>"
        if any(n.get("label_type") in ("MIXED", "MIXED-MASTER", "ILVS-MIXED-MASTER") for n in labels):
            msg += "<br><br>Karışık yükler için yükleme listesi (okunur yazı + Code 128) yüke eklenmelidir – <i>Yükleme Listesi</i> düğmesi."
        if dialog(self, "PDF hazır", "<p>%s</p>" % msg, [("ok", "Tamam", False), ("open", "PDF'i aç", True)]) == "open":
            open_path(path)

    def preview(self):
        items, _ = self.collect(self.selected_or_current())
        if not items:
            return info(self, "Önizleme", "Önizleme için dolu bir satıra tıklayın (veya satır numarasından seçin).")
        w = QWidget()
        lay = QVBoxLayout(w)
        next_ser = self.store.peek_serial()
        digits = int(self.store.settings.get("serial_digits") or 9)
        k = 0
        with Busy():
            for it in items[:6]:
                n = dict(it["norm"])
                if not n.get("serial"):
                    n["serial"] = str(next_ser + k).rjust(digits, "0")
                    k += 1
                n["_payload"] = qr_payload(n)
                g = geometry(self.store.settings)["box" if n.get("half_size") else "full"]
                pm = pixmap_from_png(label_preview_png(n, self.store.settings, int(min(110, 860 / g["W"]) * self.devicePixelRatioF())))
                pm.setDevicePixelRatio(self.devicePixelRatioF())
                cap = QLabel("Satır %d – %s %.1f × %.1f mm%s" % (it["i"] + 1, "Kutu etiketi" if n.get("half_size") else "Normal etiket", g["W"] * 25.4, g["H"] * 25.4,
                                                               "" if it["norm"].get("serial") else " (seri no örnek)"))
                cap.setObjectName("hint")
                img = QLabel()
                img.setPixmap(pm)
                lay.addWidget(cap)
                lay.addWidget(img)
        lay.addStretch(1)
        sa = scroll_of(w)
        sa.setMinimumSize(940, 640)
        dialog(self, "Önizleme", "", [("ok", "Kapat", True)], wide=True, widget=sa)

    def load_list(self):
        """Mixed-Master Load List (BAO Exhibit 6.1) – seçili satırlardan (yoksa tüm uygun satırlardan)."""
        idx = self.selected_or_current() if len(self.selected_or_current()) > 1 else range(len(self.rows))
        items, bad = self.collect(idx)
        items = [it for it in items if it["norm"].get("part") and not any(b[0] == it["i"] for b in bad)]
        if not items:
            return info(self, "Yükleme listesi", "Parça numarası olan hatasız satır bulunamadı.")
        path = save_dialog(self, "MixedMaster_LoadList_%s.pdf" % _dt.datetime.now().strftime("%Y%m%d_%H%M"), "PDF (*.pdf)")
        if not path:
            return
        try:
            pdf = build_load_list([dict(it["norm"]) for it in items], self.store.settings)
        except Exception as e:
            return info(self, "Hata", esc(str(e)))
        if write_file(self, path, pdf):
            open_path(path)

    def cert_package(self):
        """GTL sertifikasyon gönderimi: her etiket tipi ayrı PDF, ad: SupplierCode_Container / _Master / _MixedMaster."""
        idx = self.selected_or_current() if len(self.selected_or_current()) > 1 else range(len(self.rows))
        items, bad = self.collect(idx)
        items = [it for it in items if not any(b[0] == it["i"] for b in bad)]
        if not items:
            return info(self, "Sertifika paketi", "Hatasız dolu satır yok. Her etiket tipinden (Container, Master, Mixed-Master…) birer örnek satır hazırlayın.")
        d = QFileDialog.getExistingDirectory(self, "Sertifika dosyalarının kaydedileceği klasör", SETTINGS.value("last_dir", os.path.expanduser("~")))
        if not d:
            return
        SETTINGS.setValue("last_dir", d)
        seen, out = set(), []
        nxt = self.store.peek_serial()
        digits = int(self.store.settings.get("serial_digits") or 9)
        with Busy():
            for k, it in enumerate(items):
                n = dict(it["norm"])
                if n.get("label_type") in seen:
                    continue
                seen.add(n.get("label_type"))
                if not n.get("serial"):
                    n["serial"] = str(nxt + k).rjust(digits, "0")
                n["_payload"] = qr_payload(n)
                p = os.path.join(d, certification_filename(n))
                with open(p, "wb") as fh:
                    fh.write(label_pdf(n, self.store.settings))
                out.append(os.path.basename(p))
        info(self, "Sertifika paketi hazır", "%d dosya kaydedildi (her etiket ayrı dosya, örnek seri no ile):<br>• %s<br><br>"
             "Gönderim: MGTL@ford.com – soruları ayrı e-postada iletin." % (len(out), "<br>• ".join(map(esc, out))))
        open_path(d)

    # ------------------------------------------------------------ Excel şablon
    def export_template(self):
        filled = [r for r in self.rows if not row_empty(r)]
        rows = None
        if filled and ask(self, "Şablon", "Griddeki %d satır şablona yazılsın mı? (Hayır: boş şablon)" % len(filled)):
            rows = filled
        path = save_dialog(self, "GTL_Label_Template.xlsx", "Excel (*.xlsx)")
        if path and write_file(self, path, excel.template_workbook(rows, self.store.master)):
            toast("Şablon kaydedildi: " + os.path.basename(path))

    def import_template(self):
        path = open_dialog(self, "Excel (*.xlsx)")
        if not path:
            return
        try:
            rows, fatal, warns = excel.read_template(path)
        except Exception as e:
            return info(self, "Okunamadı", esc(str(e)))
        if fatal:
            return info(self, "Şablon şartnameye uygun değil", "İçe aktarılmadı:<br>• " + "<br>• ".join(map(esc, fatal))
                        + ("<br><br>Uyarılar:<br>• " + "<br>• ".join(map(esc, warns)) if warns else ""))
        if not rows:
            return info(self, "Şablon", "Şablonda veri satırı yok.")
        problems, results, serials, n_bad = [], [], {}, 0
        for exr, raw in rows:
            for key, g in KEY_GROUP.items():
                code = to_text(raw.get(key)).strip().upper()
                if key == "part":
                    code = "-".join(split_segs(code))
                rec = self.store.master[g].get(code) if code else None
                if rec:
                    for k in MASTER[g]["keys"][1:]:
                        if to_text(raw.get(k)).strip() == "" and rec.get(k):
                            raw[k] = rec[k]
            norm, err, warn = self.validate(raw)
            if norm.get("serial"):
                k2 = norm["serial_di"] + norm["serial"]
                if k2 in serials:
                    err["serial"] = "Seri no %s. satırla aynı" % serials[k2]
                serials[k2] = exr
            problems += [(exr, FBK[k].header, "HATA", m) for k, m in err.items()]
            problems += [(exr, FBK[k].header, "UYARI", m) for k, m in warn.items()]
            if err:
                n_bad += 1
            results.append((raw, norm, err))
        problems = [("-", "-", "UYARI", w) for w in warns] + problems
        mode = "all"
        if problems:
            tbl = report_table(["Excel satırı", "Kolon", "Tür", "Mesaj"], problems, ["#fde2e2" if p[2] == "HATA" else "#fff1d6" for p in problems])
            btns = [("cancel", "İptal", False)]
            if n_bad < len(rows):
                btns.append(("valid", "Sadece hatasız satırları aktar", False))
            btns.append(("all", "Hepsini aktar (hatalar işaretli)", True))
            mode = dialog(self, "Şablon kontrol raporu", "<p>%d satır okundu, <b style='color:#b00'>%d satırda hata</b> bulundu.</p>" % (len(rows), n_bad),
                          btns, wide=True, widget=tbl)
            if mode == "cancel":
                return
        if any(not row_empty(r) for r in self.rows):
            c = dialog(self, "İçe aktar", "<p>Mevcut grid satırları ne yapılsın?</p>", [("cancel", "İptal", False), ("replace", "Değiştir", False), ("append", "Sona ekle", True)])
            if c == "cancel":
                return
            if c == "replace":
                self.rows = []
        self.rows = [r for r in self.rows if not row_empty(r)]
        added = 0
        for raw, norm, err in results:
            if mode == "valid" and err:
                continue
            vals = {f.key: (to_text(raw.get(f.key)) if f.key in err else norm_to_cell(f.key, norm)) for f in FIELDS}
            if not raw.get("serial_di"):
                vals["serial_di"] = ""
            self.rows.append(vals)
            added += 1
        if not self.rows:
            self.rows.append(blank_row())
        self.render()
        self.schedule_draft()
        toast("%d satır içe aktarıldı" % added)
