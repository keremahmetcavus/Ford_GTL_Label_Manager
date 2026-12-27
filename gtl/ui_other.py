"""Ana Veri, Basım Geçmişi ve Ayarlar sayfaları."""
from __future__ import annotations

import datetime as _dt
import json
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QSizePolicy, QSpinBox, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from . import excel
from .core import FBK, KEY_GROUP, LABEL_SIZES, LINK_KEYS, MASTER, REGIONS, label_dims_mm, normalize_master
from .ui_common import Busy, ask, esc, info, open_dialog, ro_item, save_dialog, scroll_of, toast, write_file
from .ui_theme import C, Card, Combo, PageHeader, PillBar, button, kpi_row

GROUP_NAMES = {"SUP": "Tedarikçiler", "CUS": "Müşteriler", "PRT": "Parçalar", "LNK": "Eşleştirmeler"}
TABLES = dict(MASTER, LNK={"keys": LINK_KEYS, "title": "Link"})  # LNK: store.links (tedarikçi – müşteri – parça)


# ================================================================ anaveri
class ListDelegate(QStyledItemDelegate):
    def __init__(self, parent, choices_for_col):
        super().__init__(parent)
        self.choices_for_col = choices_for_col

    def createEditor(self, parent, option, index):
        ch = self.choices_for_col(index.column())
        if ch is not None:
            cb = Combo(parent)
            cb.addItems([""] + ch)
            return cb
        ed = QLineEdit(parent)
        ed.textEdited.connect(lambda t, ed=ed: (ed.setText(t.upper()) if t != t.upper() else None))
        return ed

    def setEditorData(self, editor, index):
        v = index.data(Qt.EditRole) or ""
        if isinstance(editor, QComboBox):
            editor.setCurrentIndex(max(0, editor.findText(v)))
        else:
            editor.setText(v)

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText() if isinstance(editor, QComboBox) else editor.text().upper().strip(), Qt.EditRole)


class MasterPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        self.g = "SUP"
        self.dirty = False
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        lay.addWidget(PageHeader("Ana Veri", "Tedarikçi, müşteri (Ford fabrikası) ve parça anaverisi. Etiket oluştururken kodu seçince ilgili alanlar otomatik dolar.",
                                 [button("Excel'e Aktar", "export", slot=self.export), button("Excel'den Yükle", "upload", outline=True, slot=self.import_),
                                  button("Yeni Kayıt", "add", primary=True, slot=self.new_row)]))
        kw, self.kpi = kpi_row([("SUP", "user", C["primary"], C["info_bg"], "Tedarikçi"), ("CUS", "home", C["ok"], C["ok_bg"], "Müşteri (Ford Fabrikası)"),
                                ("PRT", "package", C["warn"], C["warn_bg"], "Parça")])
        lay.addWidget(kw)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Kayıtlarda ara…")
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self.filter)
        card = Card("Kayıtlar", "data", [self.search, button("Seçileni Sil", "delete", slot=self.del_rows), button("Geri Al", "undo", slot=self.undo),
                                          button("Kaydet", "save", primary=True, slot=self.save)], pad=0)
        pw = QWidget()
        pl = QHBoxLayout(pw)
        pl.setContentsMargins(14, 10, 14, 10)
        self.pills = PillBar([(k, v) for k, v in GROUP_NAMES.items()])
        self.pills.changed.connect(self.switch)
        pl.addWidget(self.pills)
        card.bl.addWidget(pw)
        self.table = QTableWidget()
        self.table.setItemDelegate(ListDelegate(self.table, self._choices))
        self.table.itemChanged.connect(self._changed)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(34)
        card.bl.addWidget(self.table, 1)
        self.count = QLabel()
        self.count.setObjectName("hint")
        self.count.setWordWrap(True)
        self.count.setContentsMargins(14, 6, 14, 10)
        card.bl.addWidget(self.count)
        lay.addWidget(card, 1)
        self.render()

    def _choices(self, col):
        if col == 0:
            return None
        if self.g == "LNK":
            return sorted(self.store.master[KEY_GROUP[LINK_KEYS[col - 1]]])
        f = FBK[MASTER[self.g]["keys"][col - 1]]
        return f.choices if f.ftype == "LIST" else None

    def _changed(self, it):
        if not self._loading:
            self.dirty = True

    def switch(self, g):
        if g == self.g:
            return
        if self.dirty and not ask(self, "Kaydedilmemiş değişiklik", "Kaydedilmemiş değişiklikler kaybolacak. Devam edilsin mi?"):
            self.pills.btns[self.g].setChecked(True)
            self.pills.current = self.g
            return
        self.g = g
        self.render()

    def render(self):
        self._loading = True
        for g, k in self.kpi.items():
            k.set_value(len(self.store.master[g]))
        self.pills.set_counts(dict({g: len(self.store.master[g]) for g in MASTER}, LNK=len(self.store.links)))
        m = TABLES[self.g]
        if self.g == "LNK":
            rows = [dict(zip(LINK_KEYS, x)) for x in sorted(self.store.links)]
        else:
            rows = sorted(self.store.master[self.g].values(), key=lambda r: str(r.get(m["keys"][0], "")))
        self.table.clear()
        self.table.setColumnCount(len(m["keys"]) + 1)
        self.table.setRowCount(0)
        for c, h in enumerate([""] + [FBK[k].header + (" *" if i == 0 or self.g == "LNK" else "") for i, k in enumerate(m["keys"])]):
            it = QTableWidgetItem(h)
            if c:
                it.setToolTip(FBK[m["keys"][c - 1]].desc)
            self.table.setHorizontalHeaderItem(c, it)
        for r in rows:
            self._append(r)
        self.table.setColumnWidth(0, 36)
        for c in range(1, len(m["keys"]) + 1):
            self.table.setColumnWidth(c, 170)
        self._loading = False
        self.dirty = False
        self.filter()
        about = ("Etiket formunda tedarikçi seçilince yalnız eşleştirilmiş müşteriler, müşteri seçilince eşleştirilmiş parçalar listelenir; kaydedilen "
                 "etiketlerin üçlüleri buraya kendiliğinden eklenir") if self.g == "LNK" else "Kod seçilince diğer alanlar etiket formuna otomatik gelir"
        self.count.setText("%d kayıt • %s • Silmek için soldaki kutucukları işaretleyin; değişiklikler Kaydet ile kalıcı olur." % (len(rows), about))

    def _append(self, r):
        i = self.table.rowCount()
        self.table.insertRow(i)
        pick = QTableWidgetItem()
        pick.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
        pick.setCheckState(Qt.Unchecked)
        self.table.setItem(i, 0, pick)
        for c, k in enumerate(TABLES[self.g]["keys"], start=1):
            self.table.setItem(i, c, QTableWidgetItem(str(r.get(k, "") or "")))
        return i

    def filter(self):
        q = self.search.text().strip().upper()
        for i in range(self.table.rowCount()):
            hit = not q or any(q in (self.table.item(i, c).text().upper() if self.table.item(i, c) else "") for c in range(1, self.table.columnCount()))
            self.table.setRowHidden(i, not hit)

    def new_row(self):
        self._loading = True
        i = self._append({})
        self._loading = False
        self.dirty = True
        self.table.scrollToItem(self.table.item(i, 1))
        self.table.setCurrentCell(i, 1)
        self.table.editItem(self.table.item(i, 1))

    def del_rows(self):
        picked = [i for i in range(self.table.rowCount()) if self.table.item(i, 0).checkState() == Qt.Checked]
        if not picked:
            return toast("Silinecek kayıtları soldaki kutucuklardan seçin")
        for i in reversed(picked):
            self.table.removeRow(i)
        self.dirty = True
        toast("%d kayıt silindi – kalıcı olması için Kaydet'e basın" % len(picked))

    def undo(self):
        self.render()

    def read_table(self):
        keys = TABLES[self.g]["keys"]
        return [{k: (self.table.item(i, c).text().strip().upper() if self.table.item(i, c) else "") for c, k in enumerate(keys, start=1)}
                for i in range(self.table.rowCount())]

    def link_error(self, raw):
        """Eşleştirme satırı üç dolu ve anaveride tanımlı koddan oluşur."""
        return {k: "boş olamaz" if not raw.get(k) else "'%s' anaveride yok" % raw[k]
                for k in LINK_KEYS if raw.get(k) not in self.store.master[KEY_GROUP[k]]}

    def save_links(self):
        rows = [r for r in self.read_table() if any(r.values())]
        errs = ["Satır %d: " % (i + 1) + "; ".join("%s – %s" % (FBK[k].header, v) for k, v in e.items())
                for i, e in enumerate(map(self.link_error, rows)) if e]
        if errs:
            return info(self, "Kaydedilmedi", "Hataları düzeltin:<br>" + "<br>".join(map(esc, errs[:20])))
        self.store.replace_links([[r[k] for k in LINK_KEYS] for r in rows])
        toast("%d eşleştirme kaydedildi" % len(self.store.links))
        self.render()

    def save(self):
        if self.g == "LNK":
            return self.save_links()
        m = MASTER[self.g]
        items, errs, seen = [], [], set()
        for i, raw in enumerate(self.read_table()):
            if not any(raw.values()):
                continue
            data, err = normalize_master(self.g, raw)
            if err:
                errs.append("Satır %d: " % (i + 1) + "; ".join("%s – %s" % (FBK[k].header, v) for k, v in err.items()))
                continue
            key = data[m["keys"][0]]
            if key in seen:
                errs.append("Satır %d: '%s' tekrar ediyor" % (i + 1, key))
                continue
            seen.add(key)
            items.append(data)
        if errs:
            return info(self, "Kaydedilmedi", "Hataları düzeltin:<br>" + "<br>".join(map(esc, errs[:20])))
        old = self.store.master[self.g]
        ch = sum(1 for d in items if d[m["keys"][0]] not in old or any(str(old[d[m["keys"][0]]].get(k, "") or "") != str(d.get(k, "") or "") for k in m["keys"]))
        ch += sum(1 for k in old if k not in seen)
        try:
            self.store.replace_master_group(self.g, items)
        except Exception as e:
            return info(self, "Kaydedilemedi", esc(str(e)))
        toast("%d değişiklik kaydedildi" % ch)
        self.render()

    def export(self):
        path = save_dialog(self, "GTL_Anaveri.xlsx", "Excel (*.xlsx)")
        if path and write_file(self, path, excel.export_master(self.store.master, self.store.links)):
            toast("Anaveri kaydedildi: " + os.path.basename(path))

    def import_(self):
        path = open_dialog(self, "Excel (*.xlsx)")
        if not path:
            return
        try:
            rows, bad = excel.read_master(path)
        except Exception as e:
            return info(self, "Okunamadı", esc(str(e)))
        ok, links = [], []
        with Busy():
            for g, r, raw in rows:
                if g == "LNK":
                    links.append((r, {k: str(raw.get(k) or "").strip().upper() for k in LINK_KEYS}))
                    continue
                data, err = normalize_master(g, raw)
                if err:
                    bad.append("%s satır %d: " % (MASTER[g]["title"], r) + "; ".join("%s – %s" % (FBK[k].header, v) for k, v in err.items()))
                    continue
                ok.append((g, data))
            if ok:
                self.store.save_master_many(ok)
            for r, raw in links:  # kayıtlardan sonra: aynı dosyada gelen yeni kodlar da geçerli sayılır
                err = self.link_error(raw)
                if err:
                    bad.append("Link satır %d: " % r + "; ".join("%s – %s" % (FBK[k].header, v) for k, v in err.items()))
            n_link = self.store.add_links([[x[k] for k in LINK_KEYS] for _, x in links if not self.link_error(x)])
        self.render()
        info(self, "Anaveri yüklendi", "%d kayıt eklendi / güncellendi, %d yeni eşleştirme eklendi." % (len(ok), n_link)
             + ("<br><br>Aktarılmayan %d kayıt:<br>%s" % (len(bad), "<br>".join(map(esc, bad[:20]))) if bad else ""))

    def on_store_changed(self):
        if not self.dirty and self.table.state() != QAbstractItemView.EditingState:
            self.render()


# ================================================================ geçmiş
def local_time(at: str) -> str:
    try:
        return _dt.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone().strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return at[:16].replace("T", " ")


class HistoryPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        lay.addWidget(PageHeader("Basım Geçmişi", "Basılan etiketler ve seri numaraları. Seri numaraları 365 gün içinde aynı müşteriye tekrar edilmemelidir."))
        kw, self.kpi = kpi_row([("jobs", "print", C["primary"], C["info_bg"], "Basım İşi"), ("labels", "tag", C["ok"], C["ok_bg"], "Basılan Etiket"),
                                ("d30", "clock", C["warn"], C["warn_bg"], "Son 30 Gün"), ("serial", "history", C["title"], "#e8ebf3", "Sonraki Seri No")])
        lay.addWidget(kw)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Seri no / parça / PDF ara…")
        self.search.setFixedWidth(280)
        self._t = QTimer(self, singleShot=True, timeout=self.render)
        self.search.textChanged.connect(lambda: self._t.start(300))
        card = Card("Basılan Etiketler", "history", [self.search, button("Yenile", "refresh", slot=self.render)], pad=0)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Tarih", "Seri", "Parça Numarası", "Miktar", "Etiket Tipi", "Kutu", "PDF"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        card.bl.addWidget(self.table, 1)
        self.empty = QLabel("Henüz basım kaydı yok.")
        self.empty.setObjectName("hint")
        self.empty.setContentsMargins(14, 8, 14, 12)
        card.bl.addWidget(self.empty)
        lay.addWidget(card, 1)

    def set_query(self, q):
        self.search.setText(q)
        self.render()

    def render(self):
        q = self.search.text().strip().upper()
        jobs = self.store.jobs()
        since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S")
        self.kpi["jobs"].set_value(len(jobs))
        self.kpi["labels"].set_value(sum(j.get("count", 0) for j in jobs))
        self.kpi["d30"].set_value(sum(j.get("count", 0) for j in jobs if j.get("at", "") >= since))
        self.kpi["serial"].set_value(str(self.store.peek_serial()).rjust(int(self.store.settings.get("serial_digits") or 9), "0"))
        rows = []
        for j in jobs:
            at = local_time(j.get("at", ""))
            for l in j.get("labels") or []:
                if q and not any(q in str(v or "").upper() for v in (l.get("s"), l.get("p"), j.get("file"))):
                    continue
                rows.append([at, l.get("s"), l.get("p"), l.get("q"), l.get("t"), "✓" if l.get("h") else "", j.get("file", "")])
                if len(rows) > 2000:
                    break
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                self.table.setItem(r, c, ro_item(v))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.empty.setVisible(not rows)


# ================================================================ ayarlar
SPEC_HTML = """
<p style='line-height:150%'><b>BAO-1122-L (1 Temmuz 2026) ve GTL sertifikasyon dökümanlarından özet</b><br>
• <b>Etiket boyutu:</b> Kuzey & Güney Amerika, Asya-Pasifik, Afrika 4×6"; diğerleri (Avrupa) 6×8" / A5 (203.2 × 148.08 mm). Bölgeler arası sevkiyatta iki boyut da kabul edilir.<br>
• <b>D1 bloğu:</b> Avrupa & Güney Amerika: Delivery Doc/ASN (N, maks 8) + Code 128; diğer bölgeler: Line Feed Loc 2 (20L, maks 10). Mevcutsa ikisi de QR'a yazılabilir.<br>
• <b>Seri DI:</b> Container S/3S • Master M/4S • Mixed 5S • Mixed-Master M/4S • ILVS Mixed-Master (yalnız K.Amerika) G. QR'da tam olarak bir seri DI.<br>
• <b>Mixed / Mixed-Master:</b> karışık yükteki her kutuya kendi parça no ve miktarıyla <b>Mixed (5S)</b> etiketi; yükün tamamına <b>Mixed-Master</b> etiketi – parça no, açıklama ve miktar <b>yok</b> (QR'da P ve Q boş, okunur yazı yok). Ford GTL sertifikasyon geri bildirimi.<br>
• <b>QR:</b> ISO/IEC 15434 Format 06 <code>[)&gt;&lt;RS&gt;06&lt;GS&gt;…&lt;RS&gt;&lt;EOT&gt;</code>, Q hata düzeltme, 2.586 × 2.549", modül ≈ 0.035".
Ford şablonundaki DI'lar (P Q V D 8V B Z L 1L + N/20L + seri) değer yoksa boş bırakılarak yerinde tutulur; DI ile değer arasında boşluk yok; tekrar eden / tanımsız DI yok.<br>
• <b>Tarih:</b> QR'da YYMMDD (D260827), etikette DDMMMYYYY (27AUG2026).<br>
• <b>Parça no:</b> etikette önek / gövde / sonek üç satır (sol / orta / sağ), QR'da boşlukla ayrılmış.<br>
• <b>1D seri barkodu:</b> Code 128, ≥ 0.35" yükseklik, iki yanda ≥ 0.25" boşluk; sertifikasyon kontrolünde DI'sız seri no; <b>Mixed-Master'da M/4S, ILVS'de G barkodun başında</b> (BAO §4.2; DI okunur satıra basılmaz).<br>
• <b>Code 128:</b> X boyutu 0.010–0.017", % / $ + yasak, GS1 (FNC1) yasak, en az "C" tarama notu.<br>
• <b>Gönderim:</b> her etiket ayrı dosya (PDF; raster ise ≥ 300 DPI), ad: TedarikçiKodu_Container / _Master / _MixedMaster → MGTL@ford.com.<br>
• Karışık yüklerde yükleme listesi (okunur yazı + Code 128: parça, miktar, kutu sayısı) yüke eklenir.</p>
"""


class SettingsPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 18)
        outer.setSpacing(16)
        outer.addWidget(PageHeader("Ayarlar", "Sevkiyat bölgesi, etiket boyutu, baskı düzeni, seri numarası ve yedekleme.",
                                   [button("Ayarları Kaydet", "save", primary=True, slot=self.save)]))
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(16)

        def dspin(lo, hi, step, dec):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setSingleStep(step)
            s.setDecimals(dec)
            s.setFixedWidth(150)
            return s

        c1 = Card("Bölge ve Etiket Boyutu", "globe")
        f1 = QFormLayout()
        self.region = Combo()
        for k, (name, d1, size) in REGIONS.items():
            self.region.addItem("%s (D1: %s, %s)" % (name, "ASN" if d1 == "N" else "Line Feed Loc 2", size.replace("x", "×")), k)
        self.size = Combo()
        self.size.addItem("Bölgeye göre otomatik", "auto")
        self.size.addItem("6×8 / A5 – 203.2 × 148.08 mm", "6x8")
        self.size.addItem("4×6 – 152.4 × 101.6 mm", "4x6")
        self.size.addItem("Özel ölçü", "custom")
        self.w = dspin(50, 210, 0.1, 2)
        self.h = dspin(20, 148.5, 0.1, 2)
        self.bh = dspin(15, 74.25, 0.1, 2)
        self.size.currentIndexChanged.connect(self._size_changed)
        self.region.currentIndexChanged.connect(self._size_changed)
        f1.addRow("Sevkiyat bölgesi", self.region)
        f1.addRow("Etiket boyutu", self.size)
        f1.addRow("Genişlik mm", self.w)
        f1.addRow("Normal yükseklik mm", self.h)
        f1.addRow("Kutu etiketi yüksekliği mm", self.bh)
        c1.bl.addLayout(f1)
        grid.addWidget(c1, 0, 0)

        c2 = Card("Baskı", "print")
        f2 = QFormLayout()
        self.page_mode = Combo()
        self.page_mode.addItem("A4 kağıt (normal A4'e 2, kutu A4'e 4)", "a4")
        self.page_mode.addItem("Etiket boyutunda sayfa (termal yazıcı)", "label")
        self.half_mode = Combo()
        self.half_mode.addItem("Sadece kutu etiketi", "cut")
        self.half_mode.addItem("Normal boy stok + üstte Suppliers area", "stock")
        self.ox = dspin(-50, 50, 0.1, 1)
        self.oy = dspin(-50, 50, 0.1, 1)
        off = QHBoxLayout()
        off.addWidget(self.ox)
        off.addWidget(self.oy)
        off.addStretch(1)
        self.xdim = dspin(0.010, 0.017, 0.001, 3)
        self.border = QCheckBox("Çerçeve / kesim çizgisi")
        self.slashed = QCheckBox("Sıfırları eğik çizgili bas (şartname: slash zero)")
        self.serial_di = QCheckBox("Seri no barkoduna DI ekle (S/M/5S…)")
        self.serial_di.setToolTip("GTL Technical Checks 5: 1D seri barkodu DI'sız seri no içerir. Mixed-Master (M/4S) ve ILVS (G) etiketlerinde DI her zaman eklenir. Diğer tipler için sadece müşteriniz isterse açın.")
        f2.addRow("Sayfa düzeni", self.page_mode)
        f2.addRow("Kutu etiketi baskı şekli", self.half_mode)
        f2.addRow("Baskı kaydırma X / Y mm", off)
        f2.addRow("Code 128 X boyutu (inç)", self.xdim)
        f2.addRow("", self.border)
        f2.addRow("", self.slashed)
        f2.addRow("", self.serial_di)
        c2.bl.addLayout(f2)
        grid.addWidget(c2, 0, 1)

        c3 = Card("Seri Numarası", "history")
        f3 = QFormLayout()
        self.next_serial = QSpinBox()
        self.next_serial.setRange(1, 999999999)
        self.next_serial.setFixedWidth(150)
        self.digits = QSpinBox()
        self.digits.setRange(4, 9)
        self.digits.setFixedWidth(150)
        f3.addRow("Sonraki otomatik seri no", self.next_serial)
        f3.addRow("Hane sayısı (maks 9)", self.digits)
        h = QLabel("Seri numarası 365 gün içinde aynı müşteriye tekrar edilmemelidir; basım geçmişi tekrarları otomatik kontrol eder.")
        h.setObjectName("hint")
        h.setWordWrap(True)
        c3.bl.addLayout(f3)
        c3.bl.addWidget(h)
        grid.addWidget(c3, 1, 0)

        c4 = Card("Yedekleme", "save")
        h2 = QLabel("Anaveri, ayarlar, seri no sayacı ve basım geçmişi bu bilgisayarda (python_app\\data\\gtl_data.json) saklanır. Düzenli yedek alın; "
                    "yedeği başka bir bilgisayara da yükleyebilirsiniz.")
        h2.setObjectName("hint")
        h2.setWordWrap(True)
        c4.bl.addWidget(h2)
        row = QHBoxLayout()
        row.addWidget(button("Yedek Al (.json)", "save", slot=self.backup))
        row.addWidget(button("Yedeği Geri Yükle", "folder", outline=True, slot=self.restore))
        row.addStretch(1)
        c4.bl.addLayout(row)
        grid.addWidget(c4, 1, 1)

        c5 = Card("Şartname Özeti (2026)", "info")
        spec = QLabel(SPEC_HTML)
        spec.setWordWrap(True)
        spec.setStyleSheet("font-size:13px;color:#33415c;")
        c5.bl.addWidget(spec)
        grid.addWidget(c5, 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for cb in (self.region, self.size, self.page_mode, self.half_mode):  # uzun seçenek metni kartı pencereden taşırmasın
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(18)
            cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        sa = scroll_of(body)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)  # büyük yazı ölçeğinde yine sığmazsa içerik erişilebilir kalsın
        outer.addWidget(sa, 1)
        self.render()

    def _size_changed(self):
        custom = self.size.currentData() == "custom"
        for w in (self.w, self.h, self.bh):
            w.setEnabled(custom)
        if not custom:
            s = dict(self.store.settings, region=self.region.currentData(), label_size=self.size.currentData())
            W, H, B = label_dims_mm(s)
            self.w.setValue(W)
            self.h.setValue(H)
            self.bh.setValue(B)

    def render(self):
        s = self.store.settings
        self.region.setCurrentIndex(max(0, self.region.findData(s.get("region", "EU"))))
        self.size.setCurrentIndex(max(0, self.size.findData(s.get("label_size", "auto"))))
        self.page_mode.setCurrentIndex(max(0, self.page_mode.findData(s.get("page_mode", "a4"))))
        self.half_mode.setCurrentIndex(max(0, self.half_mode.findData(s.get("half_mode") or "cut")))
        W, H, B = label_dims_mm(s)
        self.w.setValue(W)
        self.h.setValue(H)
        self.bh.setValue(B)
        self._size_changed()
        self.ox.setValue(float(s.get("offset_x_mm") or 0))
        self.oy.setValue(float(s.get("offset_y_mm") or 0))
        self.xdim.setValue(float(s.get("xdim") or 0.015))
        self.digits.setValue(int(s.get("serial_digits") or 9))
        self.border.setChecked(s.get("border", True) is not False)
        self.slashed.setChecked(s.get("slashed_zero", True) is not False)
        self.serial_di.setChecked(bool(s.get("serial_bc_di")))
        self.next_serial.setValue(self.store.peek_serial())

    def save(self):
        s = {"region": self.region.currentData(), "label_size": self.size.currentData(), "page_mode": self.page_mode.currentData(),
             "label_w_mm": self.w.value(), "label_h_mm": self.h.value(), "box_h_mm": self.bh.value(), "offset_x_mm": self.ox.value(),
             "offset_y_mm": self.oy.value(), "xdim": min(0.017, max(0.010, self.xdim.value())), "serial_digits": min(9, max(4, self.digits.value())),
             "border": self.border.isChecked(), "slashed_zero": self.slashed.isChecked(), "half_mode": self.half_mode.currentData(),
             "serial_bc_di": self.serial_di.isChecked()}
        if s["label_size"] == "custom" and not (50 < s["label_w_mm"] <= 210 and 20 < s["label_h_mm"] <= 148.5 and 15 < s["box_h_mm"] <= 74.25):
            return info(self, "Geçersiz", "Ölçüler A4'e sığmalı: genişlik ≤ 210 mm, normal yükseklik ≤ 148.5 mm, kutu ≤ 74.25 mm.")
        try:
            self.store.save_settings(s)
            ns = self.next_serial.value()
            if ns >= 1 and ns != self.store.peek_serial():
                self.store.set_next_serial(ns)
            toast("Ayarlar kaydedildi")
        except Exception as e:
            info(self, "Kaydedilemedi", esc(str(e)))

    def backup(self):
        path = save_dialog(self, "GTL_Yedek_%s.json" % _dt.date.today().strftime("%Y%m%d"), "JSON (*.json)")
        if path and write_file(self, path, json.dumps(self.store.backup_data(), ensure_ascii=False, indent=1).encode("utf-8")):
            toast("Yedek kaydedildi: " + os.path.basename(path))

    def restore(self):
        path = open_dialog(self, "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return info(self, "Okunamadı", "Geçerli bir yedek dosyası değil.")
        if not isinstance(data, dict) or data.get("app") != "Ford_GTL_Label_Manager":
            return info(self, "Okunamadı", "Bu dosya Ford GTL Label Manager yedeği değil.")
        if not ask(self, "Yedeği geri yükle", "Yedekteki anaveri, ayarlar, seri no sayacı ve basım geçmişi bu bilgisayara yüklensin mi? Aynı koddaki kayıtların üzerine yazılır."):
            return
        try:
            with Busy():
                n = self.store.restore(data)
        except Exception as e:
            return info(self, "Yüklenemedi", esc(str(e)))
        info(self, "Yedek yüklendi", "%d anaveri kaydı, ayarlar ve seri no sayacı yüklendi." % n)
        self.render()
