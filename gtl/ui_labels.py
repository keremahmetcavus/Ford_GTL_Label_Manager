"""Etiket Oluştur sayfası – sade etiket listesi, düzenleme formu, görüntüleme penceresi, PDF / yükleme listesi / sertifika paketi."""
from __future__ import annotations

import datetime as _dt
import os

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import excel
from .core import (FBK, FIELD_GROUP, FIELDS, FORBIDDEN, GROUP_BY_CODE, GROUP_TITLE, KEY_GROUP, LINK_KEYS, MASTER, NAME_GROUP, NO_PART_TYPES, REGIONS, UOM_DESC,
                   build_load_list, build_pdf, certification_filename, fmt_hr, geometry, label_pdf, label_preview_png,
                   norm_to_cell, parse_bool_safe, qr_payload, readable, split_segs, to_text, today, validate_row)
from .ui_common import (SETTINGS, Busy, ask, check_list, dialog, esc, info, open_dialog, open_path, pixmap_from_png,
                        report_table, ro_item, save_dialog, scroll_of, toast, write_file)
from .ui_theme import C, Card, CheckRow, Combo, PageHeader, ScaledImage, SearchBox, StepBar, button, icon, style_completer

COLS = ["İşlemler", "Supplier GSDB", "Cust GSDB", "Part No", "Label Type", "Label Count", "Kutu Etiketi", "Durum"]
PRINTED = "_printed"  # satırdaki basım zamanı işareti (FIELDS dışı; içerik değişince silinir)
FORM_GROUPS = ["SUP", "CUS", "PRT", "LBL", "PRD", "OTH"]
AUTOFILL_KEYS = tuple(KEY_GROUP) + tuple(NAME_GROUP)
NO_PART_KEYS = ("part", "description", "quantity")  # Mixed-Master / ILVS-Mixed-Master'da boş kalır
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


def row_status(raw, err, warn):
    """(anahtar, metin, renk, ipucu) – listenin Durum sütunu."""
    if raw.get(PRINTED):
        return "printed", "Basıldı", C["ok"], "Basım: %s" % raw[PRINTED]
    tip = "\n".join("%s: %s" % (FBK[k].header, m) for k, m in list(err.items()) + list(warn.items()))
    if any("Zorunlu" in m for m in err.values()):
        return "missing", "Eksik Veri", C["warn"], tip
    if err:
        return "err", "Hatalı Veri", C["err"], tip
    return "ready", "Hazır (uyarı)" if warn else "Hazır", C["primary"], tip or "Şartnameye uygun, basılabilir"


def err_list_html(lst):
    items = []
    for i, e in lst[:15]:
        items.append("<li><b>Satır %d:</b> %s</li>" % (i + 1, "; ".join("%s – %s" % (esc(FBK[k].header), esc(m)) for k, m in e.items())))
    return "<ul>%s</ul>" % "".join(items)


def links_of(items):
    """Doğrulanmış satırlardan geçerli (tedarikçi, müşteri, parça) üçlüleri."""
    return [tuple(n[k] for k in LINK_KEYS) for n, err in items if all(n.get(k) and k not in err for k in LINK_KEYS)]


# ---------------------------------------------------------------- düzenleme formu
class LabelForm(QDialog):
    """Tek etiketin içerik formu. Eksik veriyle de kaydedilebilir (listede 'Eksik Veri' görünür)."""

    def __init__(self, parent, store, region, raw=None):
        super().__init__(parent)
        self.store, self.region = store, region
        self.raw = dict(raw or blank_row())
        self.is_new = raw is None
        self.show_all = raw is not None  # yeni formda hatalar yalnız dokunulan alanlarda gösterilir
        self.touched = set()
        self.w, self.msg = {}, {}
        self.stash = {}
        self.filled = {}  # anaveriden otomatik doldurulan değerler
        self.setWindowTitle("Yeni Etiket" if self.is_new else "Etiketi Düzenle")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 10, 0)
        il.setSpacing(14)
        for g in FORM_GROUPS:
            il.addWidget(self._group(g))
        il.addStretch(1)
        lay.addWidget(scroll_of(inner), 1)
        foot = QHBoxLayout()
        self.summary = QLabel()
        foot.addWidget(self.summary, 1)
        foot.addWidget(button("Vazgeç", slot=self.reject))
        foot.addWidget(button("Kaydet", "save", primary=True, slot=self.save))
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)  # Enter formu kapatmasın, sonraki alana geçsin
        lay.addLayout(foot)
        self.last = {k: self.text(k) for k in list(KEY_GROUP) + list(NAME_GROUP)}
        self.start = self.values()
        self.on_type()
        self.refresh()
        scr = self.screen().availableGeometry()
        self.resize(min(1040, scr.width() - 60), min(860, scr.height() - 80))

    def _group(self, g):
        card = Card(GROUP_TITLE[g], pad=14)
        head = card.findChild(QWidget, "cardHead")
        head.setStyleSheet("#cardHead{background:%s;border-top-left-radius:11px;border-top-right-radius:11px;}" % GROUP_BY_CODE[g][3])
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        for n, f in enumerate([f for f in FIELDS if f.group == g]):
            cell = QVBoxLayout()
            cell.setSpacing(3)
            cap = QLabel("" if f.ftype == "BOOL" else esc(f.header) + (" <span style='color:%s'>*</span>" % C["err"] if f.mandatory else ""))
            cap.setStyleSheet("font-size:12px;font-weight:600;color:%s;" % C["title"])
            cap.setToolTip(f.desc)
            w = self._editor(f)
            w.setToolTip("%s\nBlok: %s   DI: %s   Maks: %s" % (f.desc, f.block or "-", f.di or "-", f.maxLen or "-"))
            m = QLabel()
            m.setWordWrap(True)
            m.hide()
            cell.addWidget(cap)
            cell.addWidget(w)
            cell.addWidget(m)
            cell.addStretch(1)
            self.w[f.key], self.msg[f.key] = w, m
            grid.addLayout(cell, n // 3, n % 3)
        for c in range(3):
            grid.setColumnStretch(c, 1)
            grid.setColumnMinimumWidth(c, 200)
        card.bl.addLayout(grid)
        return card

    def _editor(self, f):
        v = self.raw.get(f.key)
        if f.ftype == "BOOL":
            w = QCheckBox(f.header)
            w.setChecked(parse_bool_safe(v))
            w.toggled.connect(lambda _: self.edited(f.key))
            return w
        if f.ftype == "LIST":
            w = Combo()
            w.addItems(([] if f.default else ["(boş)" if f.key == "uom" else "(otomatik)"]) + f.choices)
            t = to_text(v).strip().upper()
            i = w.findText(t)
            if t and i < 0:  # geçersiz değer (ör. Excel'den) kaybolmasın, hata olarak görünsün
                w.addItem(t)
                i = w.count() - 1
            w.setCurrentIndex(max(0, i))
            for n in range(w.count()):
                if f.key == "uom" and w.itemText(n) in UOM_DESC:
                    w.setItemData(n, UOM_DESC[w.itemText(n)], Combo.HINT)
            w.setFocusPolicy(Qt.StrongFocus)
            w.installEventFilter(self)
            w.currentIndexChanged.connect(lambda _: (self.edited(f.key), self.on_type() if f.key == "label_type" else None))
            return w
        if f.key in KEY_GROUP:
            w = SearchBox(to_text(v), lambda q: self.suggest(f.key, q))
            w.picked.connect(lambda _: self.autofill(f.key))
        else:
            w = QLineEdit(to_text(v))
        if f.ftype == "D":
            w.setPlaceholderText("GGAAAYYYY, ör. 25DEC2026")
        elif f.key == "serial":
            w.setPlaceholderText("Boşsa otomatik")
        w.textEdited.connect(lambda t: self._upper(w, t))
        w.textChanged.connect(lambda _: self.edited(f.key))
        w.returnPressed.connect(self.focusNextChild)
        if f.combo and f.key not in KEY_GROUP:
            g = FIELD_GROUP[f.key]
            comp = QCompleter(sorted({str(r.get(f.key)) for r in self.store.master[g].values() if r.get(f.key)}), w)
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
            w.setCompleter(comp)
            style_completer(comp)
            if f.key in AUTOFILL_KEYS:
                comp.activated.connect(lambda _: QTimer.singleShot(0, lambda: self.autofill(f.key)))
        if f.key in AUTOFILL_KEYS:
            w.editingFinished.connect(lambda: self.autofill(f.key))
        return w

    @staticmethod
    def _upper(ed, t):
        if t != t.upper():
            pos = ed.cursorPosition()
            ed.setText(t.upper())
            ed.setCursorPosition(pos)

    def eventFilter(self, o, e):
        if e.type() == QEvent.Wheel and isinstance(o, QComboBox) and not o.hasFocus():
            e.ignore()  # form kaydırılırken seçim değişmesin
            return True
        return super().eventFilter(o, e)

    # ---- arama listeleri
    def suggest(self, k, q):
        """Aramalı alanın satırları: önce seçili tedarikçi / müşteriyle eşleştirilmiş kayıtlar, eşleşme yoksa tüm anaveri."""
        g = KEY_GROUP[k]
        rec, name = self.store.master[g], MASTER[g]["keys"][1]
        ctx = {x: self.text(x) for x in LINK_KEYS[:LINK_KEYS.index(k)]}
        ctx = {x: v for x, v in ctx.items() if v}

        def find(codes):
            words, hit = q.split(), []
            for c in codes:
                d = str(rec[c].get(name) or "")
                hay = "%s %s %s" % (c, c.replace("-", ""), d.upper())
                if all(w in hay for w in words):
                    hit.append((c, d))
            return sorted(hit, key=lambda r: (not r[0].startswith(q), r[0]))[:200]

        who = {"cust_code": "tedarikçi", "part": "tedarikçi – müşteri"}.get(k)
        if ctx:
            linked = self.store.linked(k, **ctx)
            rows = find(linked)
            if rows:
                return rows
            rows = find(rec)
            what = {"cust_code": "müşteriler", "part": "parçalar"}[k]
            if rows:
                return [("", ("Bu %s için eşleşen yok, tüm %s:" if linked else "Bu %s için tanımlı kayıt yok, tüm %s:") % (who, what))] + rows
        else:
            rows = find(rec)
        return rows or [("", "Anaveride '%s' bulunamadı; yeni kod olarak yazabilirsiniz" % q if q else "Anaveride kayıt yok")]

    # ---- değerler
    def text(self, k):
        w = self.w[k]
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return "" if w.currentText().startswith("(") else w.currentText()
        return w.text().strip().upper()

    def values(self):
        return {f.key: self.text(f.key) for f in FIELDS}

    def on_type(self):
        """Mixed-Master'da parça no / açıklama / miktar yoktur: alanlar kapatılır, tip geri alınırsa değerler döner."""
        off = self.text("label_type") in NO_PART_TYPES
        for k in NO_PART_KEYS:
            w = self.w[k]
            if off and w.isEnabled():
                self.stash[k] = w.text()
                w.setEnabled(False)
                w.clear()
                w.setPlaceholderText("Mixed-Master etiketinde olmaz")
            elif not off and not w.isEnabled():
                w.setEnabled(True)
                w.setPlaceholderText("")
                w.setText(self.stash.get(k, ""))

    def edited(self, k):
        self.touched.add(k)
        if hasattr(self, "start"):
            self.refresh()

    def autofill(self, k):
        txt = self.text(k)
        if txt == self.last.get(k):
            return
        self.last[k] = txt
        if k in KEY_GROUP:
            g = KEY_GROUP[k]
            key = txt
            if k == "part":
                segs = split_segs(txt)
                if segs and not FORBIDDEN.search(txt):
                    key = "-".join(segs)
                    self.w[k].setText(key)
                    self.last[k] = key
            rec = self.store.master[g].get(key) if key else None
            if rec:
                for f in MASTER[g]["keys"][1:]:
                    if rec.get(f) not in (None, ""):
                        self.set_value(f, rec[f])
                        self.filled[f] = self.text(f)
                    elif self.filled.get(f) and self.text(f) == self.filled[f]:
                        self.set_value(f, "")  # önceki kayıttan otomatik dolan değer yeni kayıtta yoksa kalmasın
                        self.filled.pop(f)
                toast("%s '%s' anaveriden dolduruldu" % (MASTER[g]["title"], key))
        elif txt:
            g = NAME_GROUP[k]
            kf = MASTER[g]["keys"][0]
            if not self.text(kf):
                hits = [r for r in self.store.master[g].values() if r.get(MASTER[g]["keys"][1]) == txt]
                if len(hits) == 1:
                    self.set_value(kf, hits[0][kf])

    def set_value(self, k, v):
        w = self.w[k]
        if isinstance(w, QComboBox):
            i = w.findText(to_text(v).strip().upper()) if to_text(v).strip() else 0
            if i >= 0:
                w.setCurrentIndex(i)
        elif not w.isEnabled():
            self.stash[k] = to_text(v)
        else:
            w.setText(to_text(v))
        if k in self.last:
            self.last[k] = self.text(k)

    def refresh(self):
        vals = self.values()
        _, err, warn = validate_row(vals, self.region)
        for k, m in self.msg.items():
            t, col = (err[k], C["err"]) if k in err else ((warn[k], C["warn"]) if k in warn else ("", ""))
            if not (self.show_all or k in self.touched):
                t = ""
            m.setText(t)
            m.setStyleSheet("font-size:11px;color:%s;" % col if t else "")
            m.setVisible(bool(t))
            w = self.w[k]
            if isinstance(w, QComboBox) and bool(w.property("invalid")) != bool(t and k in err):
                w.setProperty("invalid", bool(t and k in err))
                w.style().unpolish(w)
                w.style().polish(w)
        miss = sum(1 for m in err.values() if "Zorunlu" in m)
        bad = len(err) - miss
        parts = (["%d zorunlu alan eksik" % miss] if miss else []) + (["%d alan hatalı" % bad] if bad else [])
        self.summary.setText(" • ".join(parts) if parts else "Tüm alanlar uygun")
        self.summary.setStyleSheet("font-weight:600;color:%s;" % (C["err"] if bad else (C["warn"] if miss else C["ok"])))

    def save(self):
        for k in self.last:
            self.autofill(k)
        vals = self.values()
        if row_empty(vals):
            return info(self, "Etiket", "Kaydetmek için en az bir alan doldurun.")
        if any(to_text(vals[f.key]) != to_text(self.start[f.key]) for f in FIELDS):
            self.raw.pop(PRINTED, None)  # içerik değişti: yeni içerik henüz basılmadı
        self.raw.update(vals)
        n, err, _ = validate_row(vals, self.region)
        self.store.add_links(links_of([(n, err)]))
        self.accept()

    def reject(self):
        if self.values() != self.start and not ask(self, "Vazgeç", "Yaptığınız değişiklikler kaydedilmedi. Form kapatılsın mı?", yes="Kaydetmeden kapat", no="Forma dön"):
            return
        super().reject()


# ---------------------------------------------------------------- görüntüleme penceresi
class LabelView(QDialog):
    """Etiket önizleme ve şartname kontrol listesi. exec() sonrası want_edit=True ise düzenleme istenmiştir."""

    def __init__(self, parent, store, region, raw, no):
        super().__init__(parent)
        self.want_edit = False
        self.setWindowTitle("Etiket Önizleme & Kontrol – Satır %d" % no)
        norm, err, warn = validate_row(raw, region)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)
        body = QHBoxLayout()
        body.setSpacing(14)
        left = Card("Etiket Önizleme", "eye", pad=14)
        li = QWidget()
        ll = QVBoxLayout(li)
        ll.setContentsMargins(0, 0, 4, 0)
        self.img = ScaledImage()
        cap = QLabel()
        cap.setObjectName("hint")
        ll.addWidget(self.img)
        ll.addWidget(cap)
        ll.addStretch(1)
        left.bl.addWidget(scroll_of(li), 1)
        body.addWidget(left, 3)

        right = Card("Kontrol", "checkcircle", pad=14)
        ri = QWidget()
        rl = QVBoxLayout(ri)
        rl.setContentsMargins(0, 0, 4, 0)
        cats = {}
        for n, src in enumerate((err, warn)):
            for k, m in src.items():
                cats.setdefault(check_cat(k, m), [0, 0])[n] += 1
        ok = 0
        for k, t in CHECKS:
            e, w = cats.get(k, [0, 0])
            row = CheckRow(t)
            row.set_state("err" if e else ("warn" if w else "ok"), "%d hata" % e if e else ("%d uyarı" % w if w else ""))
            ok += not e
            rl.addWidget(row)
        msgs = "".join("<p style='margin:3px 0;color:%s'><b>%s:</b> %s</p>" % (col, esc(FBK[k].header), esc(m))
                       for src, col in ((err, C["err"]), (warn, C["warn"])) for k, m in src.items())
        if msgs:
            ml = QLabel(msgs)
            ml.setWordWrap(True)
            rl.addWidget(ml)
        if not norm.get("serial"):
            norm["serial"] = str(store.peek_serial()).rjust(int(store.settings.get("serial_digits") or 9), "0")
            auto = " • seri no örnek (basımda otomatik verilir)"
        else:
            auto = ""
        norm["_payload"] = qr_payload(norm)
        qr = QLabel("QR içeriği\n" + readable(norm["_payload"]).replace("<GS>", "<GS>\n"))
        qr.setTextFormat(Qt.PlainText)
        qr.setWordWrap(True)
        qr.setTextInteractionFlags(Qt.TextSelectableByMouse)
        qr.setStyleSheet("font-family:Consolas;font-size:11px;color:#33415c;background:#f5f7fb;border-radius:6px;padding:6px;")
        rl.addWidget(qr)
        rl.addStretch(1)
        right.bl.addWidget(scroll_of(ri), 1)
        body.addWidget(right, 2)
        lay.addLayout(body, 1)

        foot = QHBoxLayout()
        score = QLabel("%d/%d kontrol başarılı" % (ok, len(CHECKS)))
        score.setStyleSheet("font-size:15px;font-weight:700;color:%s;" % (C["err"] if err else C["ok"]))
        foot.addWidget(score, 1)
        foot.addWidget(button("Düzenle", "edit", slot=self._edit))
        foot.addWidget(button("Kapat", primary=True, slot=self.accept))
        lay.addLayout(foot)

        g = geometry(store.settings)["box" if norm.get("half_size") else "full"]
        try:
            self.img.set_pixmap(pixmap_from_png(label_preview_png(norm, store.settings, int(1500 / g["W"]))))
        except Exception as e:
            self.img.setText(esc(str(e)))
        cap.setText("%s • %.1f × %.1f mm • %s%s" % ("Kutu etiketi" if norm.get("half_size") else "Normal etiket", g["W"] * 25.4, g["H"] * 25.4,
                                                   norm.get("label_type"), auto))
        scr = self.screen().availableGeometry()
        self.resize(min(1180, scr.width() - 60), min(720, scr.height() - 80))

    def _edit(self):
        self.want_edit = True
        self.accept()


# ---------------------------------------------------------------- sayfa
class LabelsPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        self._draft_timer = QTimer(self, singleShot=True, timeout=lambda: self.store.save_draft(self.rows))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        self.region = Combo()
        for k, (name, d1, size) in REGIONS.items():
            self.region.addItem("%s  •  D1: %s  •  %s" % (name, "ASN (N)" if d1 == "N" else "Line Feed (20L)", size.replace("x", "×")), k)
        self.region.setCurrentIndex(max(0, self.region.findData(self.store.settings.get("region", "EU"))))
        self.region.setToolTip("Sevkiyat bölgesi: D1 bloğu (ASN / Line Feed Loc 2) ve otomatik etiket boyutu buna göre belirlenir")
        self.region.currentIndexChanged.connect(self.on_region)
        lay.addWidget(PageHeader("Etiket Oluşturma", "Ford GTL (BAO-1122-L, 2026) etiketlerini hazırlayın, şartnameye göre doğrulayın ve PDF olarak çıkarın.",
                                 [self.region, button("Şablon İndir", "download", slot=self.export_template),
                                  button("Şablon Yükle", "upload", outline=True, slot=self.import_template),
                                  button("Etiket Ekle", "add", primary=True, slot=self.add_row)]))

        self.clear_btn = button("Tümünü Temizle", "clear", slot=self.clear_rows)
        card = Card("Etiket Listesi", "list", [self.clear_btn], pad=0)
        self.grid = QTableWidget(0, len(COLS))
        self.grid.setHorizontalHeaderLabels(COLS)
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.grid.setShowGrid(False)
        self.grid.setWordWrap(False)
        self.grid.setAlternatingRowColors(False)
        self.grid.verticalHeader().setDefaultSectionSize(46)
        hh = self.grid.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for c, w in enumerate((164, 104, 94, 200, 148, 92, 92, 122)):
            self.grid.setColumnWidth(c, w)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setMinimumSectionSize(80)
        self.grid.cellDoubleClicked.connect(lambda r, _c: self.edit_row(r))
        QShortcut(QKeySequence(Qt.Key_Delete), self.grid, activated=self.del_selected, context=Qt.WidgetShortcut)
        card.bl.addWidget(self.grid, 1)
        self.empty = QLabel("Listede etiket yok. \"Etiket Ekle\" ile yeni etiket girin veya \"Şablon Yükle\" ile Excel'den alın.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet("color:%s;font-size:14px;padding:40px;" % C["muted"])
        card.bl.addWidget(self.empty, 1)
        foot = QWidget()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(14, 10, 14, 12)
        hint = QLabel("Ctrl veya Shift ile birden çok satır seçebilirsiniz. Seçim yoksa basılmamış tüm etiketler basılır.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        fl.addWidget(hint, 1)
        fl.addWidget(button("Yükleme Listesi", "list", slot=self.load_list))
        fl.addWidget(button("Sertifika Paketi", "certificate", slot=self.cert_package))
        fl.addWidget(button("ETİKET ÇIKAR (PDF)", "print", primary=True, slot=self.print_labels))
        card.bl.addWidget(foot)
        lay.addWidget(card, 1)
        self.steps = StepBar(["Bilgi Girişi", "Doğrulama", "Etiket Çıkarma", "Kayıt"])
        lay.addWidget(self.steps)
        # satır düğmeleri yalnız simge: mavi düzenle, yeşil görüntüle, turuncu kopyala, kırmızı sil
        self._icons = {g: icon(g, C[col], 17) for g, col in (("edit", "primary"), ("eye", "ok"), ("copy", "warn"), ("delete", "err"))}
        self.rows: list[dict] = [r for r in (dict(blank_row(), **d) for d in self.store.load_draft()) if not row_empty(r)]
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

    def schedule_draft(self):
        self._draft_timer.start(2500)

    # ------------------------------------------------------------ liste
    def render(self):
        self.grid.setUpdatesEnabled(False)
        self.grid.clearSelection()
        self.grid.setRowCount(len(self.rows))
        for i in range(len(self.rows)):
            self.paint_row(i)
        self.grid.setUpdatesEnabled(True)
        self.update_status()

    def _actions(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(6)
        for text, g, fn in (("Düzenle", "edit", self.edit_row), ("Görüntüle", "eye", self.view_row), ("Kopyala", "copy", self.dup_row), ("Sil", "delete", self.del_row)):
            b = QPushButton()
            b.setObjectName("rowbtn")
            b.setProperty("act", g)
            b.setToolTip(text)
            b.setAccessibleName(text)
            b.setIcon(self._icons[g])
            b.setIconSize(QSize(17, 17))
            b.setFixedSize(32, 30)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            # satır numarası tıklama anında hücreden bulunur (silme/ekleme sonrası kaymaz)
            b.clicked.connect(lambda _=False, fn=fn, w=w: fn(self.grid.indexAt(w.pos()).row()))
            lay.addWidget(b)
        lay.addStretch(1)
        return w

    def paint_row(self, i):
        raw = self.rows[i]
        n, err, warn = self.validate(raw)
        if self.grid.cellWidget(i, 0) is None:
            self.grid.setCellWidget(i, 0, self._actions())
        self.grid.setVerticalHeaderItem(i, QTableWidgetItem(str(i + 1)))
        vals = [to_text(raw.get("supplier")), to_text(raw.get("cust_code")), to_text(raw.get("part")), n.get("label_type") or "",
                to_text(raw.get("copies")) or "1", "Evet" if n.get("half_size") else "Hayır"]
        tips = [raw.get("supplier_name"), raw.get("customer"), raw.get("description"), "", "", ""]
        for c, (v, t) in enumerate(zip(vals, tips), start=1):
            it = ro_item(v or "–", fg=None if v else C["muted"])
            it.setToolTip(to_text(t))
            self.grid.setItem(i, c, it)
        _, text, col, tip = row_status(raw, err, warn)
        it = ro_item("● " + text, fg=col, bold=True)
        it.setToolTip(tip)
        self.grid.setItem(i, len(COLS) - 1, it)

    def update_status(self):
        states = [row_status(r, *self.validate(r)[1:])[0] for r in self.rows]
        self.grid.setVisible(bool(states))
        self.empty.setVisible(not states)
        self.clear_btn.setEnabled(bool(states))
        pend = [s for s in states if s != "printed"]
        self.steps.set_active(0 if not states else (3 if not pend else (1 if any(s != "ready" for s in pend) else 2)))

    def selected(self):
        return sorted(x.row() for x in self.grid.selectionModel().selectedRows())

    # ------------------------------------------------------------ satır işlemleri
    def add_row(self):
        d = LabelForm(self, self.store, self.reg)
        if d.exec():
            self.rows.append(d.raw)
            self._added(len(self.rows) - 1)

    def _added(self, i):
        self.grid.setRowCount(len(self.rows))
        self.paint_row(i)
        self.update_status()
        self.grid.scrollToBottom()
        self.schedule_draft()

    def edit_row(self, i):
        if not 0 <= i < len(self.rows):
            return
        d = LabelForm(self, self.store, self.reg, self.rows[i])
        if d.exec():
            self.rows[i] = d.raw
            self.paint_row(i)
            self.update_status()
            self.schedule_draft()

    def view_row(self, i):
        if not 0 <= i < len(self.rows):
            return
        with Busy():
            d = LabelView(self, self.store, self.reg, self.rows[i], i + 1)
        d.exec()
        if d.want_edit:
            self.edit_row(i)

    def dup_row(self, i):
        if not 0 <= i < len(self.rows):
            return
        r = dict(self.rows[i], serial="")
        r.pop(PRINTED, None)
        self.rows.append(r)
        self._added(len(self.rows) - 1)
        toast("Satır %d kopyalandı → satır %d" % (i + 1, len(self.rows)))

    def del_row(self, i):
        if 0 <= i < len(self.rows):
            self._delete([i])

    def del_selected(self):
        s = self.selected()
        if s:
            self._delete(s)

    def _delete(self, idx):
        what = "Satır %d (%s)" % (idx[0] + 1, esc(to_text(self.rows[idx[0]].get("part")) or "parça no yok")) if len(idx) == 1 else "%d etiket" % len(idx)
        if not ask(self, "Sil", "%s listeden silinsin mi?" % what, yes="Sil", no="Vazgeç"):
            return
        self.rows = [r for i, r in enumerate(self.rows) if i not in set(idx)]
        self.render()
        self.schedule_draft()

    def clear_rows(self):
        if ask(self, "Temizle", "Listedeki tüm etiketler silinsin mi?"):
            self.rows = []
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
    def print_scope(self):
        """Basılacak satırlar: seçili olanlar veya basılmamış olanların tümü; belirsizse sorar. Vazgeçilirse None."""
        sel = self.selected()
        pend = [i for i, r in enumerate(self.rows) if not r.get(PRINTED)]
        if sel and sel != pend:
            btns = [("cancel", "Vazgeç", False)] + ([("pend", "Basılmamış tümü (%d)" % len(pend), False)] if pend else []) + [("sel", "Seçili olanlar (%d)" % len(sel), True)]
            c = dialog(self, "Hangi etiketler basılsın?", "<p>Listede %d satır seçili.</p>" % len(sel), btns)
            return {"sel": sel, "pend": pend}.get(c)
        if not pend and self.rows:
            ok = ask(self, "Yeniden bas", "Listedeki tüm etiketler zaten basıldı. Hepsi yeniden basılsın mı?<br>Seri numarası boş olanlara yeni numara verilir.")
            return list(range(len(self.rows))) if ok else None
        return pend

    def print_labels(self):
        idx = self.print_scope()
        if idx is None:
            return
        items, bad = self.collect(idx)
        if not items:
            return info(self, "Etiket çıkar", "Basılacak etiket yok.")
        if bad:
            bad_i = {b[0] for b in bad}
            good = [it for it in items if it["i"] not in bad_i]
            btns = [("cancel", "Kapat", not good)] + ([("good", "Yalnız uygun olanları bas (%d)" % len(good), True)] if good else [])
            if dialog(self, "Eksik veya hatalı etiketler", "<p>Şartnameye uymayan %d etiket basılamaz:</p>%s" % (len(bad), err_list_html(bad)), btns, wide=True) != "good":
                return
            items = good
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
        self.store.add_links(links_of([(it["norm"], {}) for it in items]))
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
        now = _dt.datetime.now().strftime("%d.%m.%Y %H:%M")
        for it in items:
            self.rows[it["i"]][PRINTED] = now
            self.paint_row(it["i"])
        self.update_status()
        self.store.save_draft(self.rows)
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

    def load_list(self):
        """Mixed-Master Load List (BAO Exhibit 6.1) – seçili satırlardan (yoksa tüm uygun satırlardan)."""
        idx = self.selected() or range(len(self.rows))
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
        idx = self.selected() or range(len(self.rows))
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
        if filled and ask(self, "Şablon", "Listedeki %d etiket şablona yazılsın mı? (Hayır: boş şablon)" % len(filled)):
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
            c = dialog(self, "İçe aktar", "<p>Listedeki mevcut etiketler ne yapılsın?</p>", [("cancel", "İptal", False), ("replace", "Değiştir", False), ("append", "Sona ekle", True)])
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
        self.render()
        self.schedule_draft()
        toast("%d satır içe aktarıldı" % added)
