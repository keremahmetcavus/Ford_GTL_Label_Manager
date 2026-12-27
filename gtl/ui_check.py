"""Etiket Denetimi sayfası – dosya listesi ve durum; ayrıntılı sonuç PDF raporundadır (checker.build_report)."""
from __future__ import annotations

import datetime as _dt
import os

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QSpinBox, QTableWidget,
                               QVBoxLayout, QWidget)

from . import checker
from .checker import REGION_NAMES
from .ui_common import SETTINGS, Busy, open_dialog, open_path, ro_item, save_dialog, toast, write_file
from .ui_theme import C, Card, Combo, PageHeader, StepBar, button, icon

EXTS = (".pdf",) + checker.IMAGE_EXT


class Worker(QObject):
    status = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, files, opts):
        super().__init__()
        self.files, self.opts = files, opts

    def run(self):
        try:
            self.done.emit(checker.run_check(self.files, self.opts, self.status.emit))
        except Exception as e:  # pragma: no cover
            self.failed.emit(str(e))


class CheckPage(QWidget):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        self.entries: list[dict] = []   # {"path", "results": None (bekliyor) veya dosyadaki etiketlerin sonuçları}
        self.opts = None
        self.running = False
        self._thread = None
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        lay.addWidget(PageHeader("Etiket Denetimi", "Tedarikçi etiketlerini BAO-1122-L ve GTL sertifikasyon kurallarına göre denetleyin; ayrıntılar PDF raporundadır.",
                                 [button("Klasör Ekle", "folder", outline=True, slot=self.pick_folder),
                                  button("Etiket Ekle", "add", primary=True, slot=self.pick)]))
        self.clear_btn = button("Listeyi Temizle", "clear", slot=self.clear_files)
        card = Card("Etiket Dosyaları", "list", [self.clear_btn], pad=0)
        top = QWidget()
        opt = QHBoxLayout(top)
        opt.setContentsMargins(14, 10, 14, 10)
        self.std = Combo()
        for v, t in (("auto", "Standart: otomatik"), ("a5", "Normal 6×8 (203.2 × 148.08)"), ("4x6", "Normal 4×6 (152.4 × 101.6)"),
                     ("box8", "Kutu 203.2 × 74.04"), ("box6", "Kutu 152.4 × 50.8")):
            self.std.addItem(t, v)
        self.region = Combo()
        self.region.addItem("Bölge: QR'dan otomatik", "auto")
        for k, n in REGION_NAMES.items():
            self.region.addItem("Bölge: " + n, k)
        self.region.setCurrentIndex(max(0, self.region.findData(self.store.settings.get("region", "EU"))))
        self.region.setToolTip("Avrupa / Güney Amerika: D1'de ASN (N) + barkod zorunlu. Diğer bölgeler: Line Feed Loc 2 (20L)")
        self.dpi = Combo()
        self.dpi.addItems(["300 dpi", "400 dpi", "600 dpi"])
        self.dpi.setCurrentIndex(1)
        self.dpi.setToolTip("PDF okuma çözünürlüğü")
        self.idpi = QSpinBox()
        self.idpi.setRange(0, 1200)
        self.idpi.setPrefix("Görüntü DPI: ")
        self.idpi.setSpecialValueText("Görüntü DPI: dosyadan")
        for w in (self.std, self.region, self.dpi, self.idpi):
            opt.addWidget(w)
        opt.addStretch(1)
        card.bl.addWidget(top)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Dosya", "Durum"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 460)
        QShortcut(QKeySequence(Qt.Key_Delete), self.table, activated=self.del_selected, context=Qt.WidgetShortcut)
        card.bl.addWidget(self.table, 1)
        foot = QWidget()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(14, 10, 14, 12)
        self.status = QLabel("PDF veya görüntü (PNG/JPG) dosyalarını bu pencereye sürükleyip bırakabilirsiniz. Dosyalar sadece bu bilgisayarda işlenir.")
        self.status.setObjectName("hint")
        self.status.setWordWrap(True)
        fl.addWidget(self.status, 1)
        self.rep_btn = button("Rapor PDF", "doc", slot=self.save_report)
        fl.addWidget(self.rep_btn)
        self.run_btn = button("Denetimi Başlat", "play", primary=True, slot=self.run)
        fl.addWidget(self.run_btn)
        card.bl.addWidget(foot)
        lay.addWidget(card, 1)
        self.steps = StepBar(["Etiket Yükleme", "Otomatik Denetim", "Raporlama"])
        lay.addWidget(self.steps)
        self.render_list()

    # ------------------------------------------------------------ dosyalar
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = []
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if os.path.isdir(p):
                paths += [os.path.join(p, f) for f in sorted(os.listdir(p))]
            else:
                paths.append(p)
        self.add_files(paths)

    def add_files(self, paths):
        have = {e["path"] for e in self.entries}
        n = 0
        for p in paths:
            if p and p.lower().endswith(EXTS) and os.path.isfile(p) and p not in have:
                self.entries.append({"path": p, "results": None})
                have.add(p)
                n += 1
        if n:
            toast("%d dosya eklendi" % n)
        self.render_list()

    def pick(self):
        self.add_files(open_dialog(self, "Etiketler (*.pdf *.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff)", multi=True))

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Etiket klasörü", SETTINGS.value("last_dir", os.path.expanduser("~")))
        if d:
            SETTINGS.setValue("last_dir", d)
            self.add_files([os.path.join(d, f) for f in sorted(os.listdir(d))])

    def del_selected(self):
        idx = {x.row() for x in self.table.selectionModel().selectedRows()}
        if idx and not self.running:
            self.entries = [e for i, e in enumerate(self.entries) if i not in idx]
            self.render_list()

    def clear_files(self):
        self.entries = []
        self.render_list()

    # ------------------------------------------------------------ liste
    def entry_status(self, e):
        """(metin, renk, ipucu)"""
        if self.running and e["path"] in self._files:
            return "Denetleniyor…", C["warn"], ""
        if e["results"] is None:
            return "Bekliyor", C["muted"], "Denetimi Başlat'a basın"
        rs = e["results"]
        pct, bad = checker.accuracy(rs), sum(1 for r in rs if not r["ok"])
        n_err, n_warn = sum(r["nErr"] for r in rs), sum(r["nWarn"] for r in rs)
        if not any(r.get("payload") for r in rs):
            return "%%%d doğru  –  Okunamadı" % pct, C["err"], "\n".join(f["msg"] for r in rs for f in r["findings"][:2])
        text = "%%%d doğru  –  %s" % (pct, "Hatalı" if bad else "Uygun")
        notes = ["%d hata" % n_err] if n_err else []
        if n_warn:
            notes.append("%d uyarı" % n_warn)
        if len(rs) > 1:
            notes.insert(0, "%d/%d etiket hatalı" % (bad, len(rs)) if bad else "%d etiket" % len(rs))
        return text + ("  (%s)" % ", ".join(notes) if notes else ""), C["err"] if bad else C["ok"], "Ayrıntılar Rapor PDF'te"

    def render_list(self):
        self.table.clearSelection()
        self.table.setRowCount(len(self.entries))
        ic = icon("doc", C["muted"], 16)
        for i, e in enumerate(self.entries):
            it = ro_item(os.path.basename(e["path"]))
            it.setIcon(ic)
            it.setToolTip(e["path"])
            self.table.setItem(i, 0, it)
            text, col, tip = self.entry_status(e)
            it = ro_item("● " + text, fg=col, bold=True)
            it.setToolTip(tip)
            self.table.setItem(i, 1, it)
        done = [e for e in self.entries if e["results"] is not None]
        self.steps.set_active(1 if self.running else (2 if self.entries and len(done) == len(self.entries) else 0))
        self.rep_btn.setEnabled(bool(done) and not self.running)
        self.run_btn.setEnabled(bool(self.entries) and not self.running)
        self.clear_btn.setEnabled(bool(self.entries) and not self.running)

    # ------------------------------------------------------------ denetim
    def run(self):
        if self.running or not self.entries:
            return
        self.opts = {"std": self.std.currentData(), "region": self.region.currentData(), "dpi": int(self.dpi.currentText().split()[0]),
                     "imageDpi": self.idpi.value()}
        self._files = [e["path"] for e in self.entries]
        self.running = True
        self.status.setText("Başlıyor…")
        self._thread = QThread(self)
        self._worker = Worker(self._files, self.opts)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.status.connect(self.status.setText)
        self._worker.done.connect(self.finished)
        self._worker.failed.connect(self.failed)
        self._worker.done.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.start()
        self.render_list()

    def failed(self, msg):
        self.running = False
        self.status.setText("Hata: " + msg)
        self.render_list()

    def finished(self, results):
        self.running = False
        by_path = {}
        for r in results:
            by_path.setdefault(r["path"], []).append(r)
        for e in self.entries:  # denetim sırasında eklenen dosyalar "Bekliyor" kalır
            if e["path"] in by_path:
                e["results"] = by_path[e["path"]]
        bad = sum(1 for r in results if not r["ok"])
        self.status.setText("%d etiket denetlendi: doğruluk %%%d, %d etiket uygun değil. Ayrıntılar için Rapor PDF." % (len(results), checker.accuracy(results), bad))
        try:
            self.store.add_check({"files": len(self._files), "total": len(results), "ok": len(results) - bad, "err": bad})
        except Exception:
            pass
        self.render_list()

    def save_report(self):
        done = [e for e in self.entries if e["results"]]
        if not done:
            return
        path = save_dialog(self, "GTL_Denetim_%s.pdf" % _dt.datetime.now().strftime("%Y%m%d_%H%M"), "PDF (*.pdf)")
        if not path:
            return
        self.status.setText("Rapor hazırlanıyor…")
        try:
            with Busy():
                pdf = checker.build_report([r for e in done for r in e["results"]], self.opts or {"std": "auto", "region": "auto"}, [e["path"] for e in done])
        except Exception as e:
            self.status.setText("Rapor oluşturulamadı: %s" % e)
            return
        if write_file(self, path, pdf):
            self.status.setText("Rapor kaydedildi: " + os.path.basename(path))
            self.steps.set_active(3)
            open_path(path)
