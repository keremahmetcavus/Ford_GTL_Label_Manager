"""Etiket Denetimi sayfası – tedarikçi etiketlerini BAO-1122-L ve GTL sertifikasyon kontrollerine göre denetler."""
from __future__ import annotations

import datetime as _dt
import io
import os

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton,
                               QSpinBox, QSplitter, QStackedWidget, QTableWidget, QVBoxLayout, QWidget)

from . import checker
from .checker import CATEGORIES, HATA, REGION_NAMES, STANDARDS, readable
from .ui_common import SETTINGS, esc, open_dialog, open_path, ro_item, save_dialog, scroll_of, toast, write_file
from .ui_theme import C, Card, CheckRow, PageHeader, PillBar, StepBar, button, icon, kpi_row

EXTS = (".pdf",) + checker.IMAGE_EXT
TYPE_TR = {"CONTAINER": "Container", "MASTER": "Master", "MIXED": "Mixed", "MIXED-MASTER": "Mixed-Master"}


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


def pil_to_pixmap(im) -> QPixmap:
    b = io.BytesIO()
    im.save(b, "PNG")
    pm = QPixmap()
    pm.loadFromData(b.getvalue(), "PNG")
    return pm


class ScaledImage(QLabel):
    def __init__(self):
        super().__init__()
        self._pm = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(120)
        self.setStyleSheet("background:#eef2f8;border-radius:10px;")

    def set_pixmap(self, pm):
        self._pm = pm
        self._rescale()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def _rescale(self):
        if self._pm is None or self._pm.isNull():
            self.clear()
            return
        w = max(100, self.width() - 16)
        pm = self._pm.scaledToWidth(w, Qt.SmoothTransformation)
        self.setPixmap(pm)
        self.setMinimumHeight(min(pm.height() + 16, 900))


class CheckPage(QWidget):
    checked = Signal(object)

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        self.entries: list[dict] = []   # {"path", "status": pending/ok/err, "result", "at"}
        self.opts = None
        self._thread = None
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        lay.addWidget(PageHeader("Etiket Denetim Merkezi", "Tedarikçi etiketlerini tek ekranda kontrol edin; BAO-1122-L ve GTL sertifikasyon kontrollerine uygunluğu doğrulayın.",
                                 [button("Etiket Ekle", "add", primary=True, slot=self.pick),
                                  button("Toplu İçe Aktar", "download", outline=True, slot=self.pick_folder)]))
        kw, self.kpi = kpi_row([("all", "tag", C["primary"], C["info_bg"], "Toplam Etiket"), ("pending", "clock", C["warn"], C["warn_bg"], "Denetim Bekliyor"),
                                ("ok", "checkcircle", C["ok"], C["ok_bg"], "Uygun"), ("err", "warn", C["err"], C["err_bg"], "Hata Bulundu")])
        lay.addWidget(kw)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(14)
        self.clear_btn = button("", "delete", slot=self.clear_files)
        self.clear_btn.setToolTip("Listeyi temizle")
        left = Card("Etiket Listesi", "list", [self.clear_btn], pad=0)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(14, 10, 14, 6)
        self.pills = PillBar([("all", "Tümü"), ("pending", "Bekliyor"), ("ok", "Uygun"), ("err", "Hatalı")])
        self.pills.changed.connect(lambda _: self.render_list())
        tl.addWidget(self.pills)
        opt = QHBoxLayout()
        self.std = QComboBox()
        for v, t in (("auto", "Standart: otomatik"), ("a5", "Normal 6×8 (203.2 × 148.08)"), ("4x6", "Normal 4×6 (152.4 × 101.6)"),
                     ("box8", "Kutu 203.2 × 74.04"), ("box6", "Kutu 152.4 × 50.8")):
            self.std.addItem(t, v)
        self.region = QComboBox()
        self.region.addItem("Bölge: QR'dan otomatik", "auto")
        for k, n in REGION_NAMES.items():
            self.region.addItem("Bölge: " + n, k)
        self.region.setCurrentIndex(max(0, self.region.findData(self.store.settings.get("region", "EU"))))
        self.region.setToolTip("Avrupa / Güney Amerika: D1'de ASN (N) + barkod zorunlu. Diğer bölgeler: Line Feed Loc 2 (20L)")
        self.dpi = QComboBox()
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
        tl.addLayout(opt)
        left.bl.addWidget(top)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Dosya / Etiket", "Parça Numarası", "Tedarikçi", "Seri No", "Tip", "Son Denetim", "Durum"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.currentCellChanged.connect(lambda r, *_: self.show_detail(r))
        left.bl.addWidget(self.table, 1)
        self.drop_hint = QLabel("PDF veya görüntü (PNG/JPG) dosyalarını bu pencereye sürükleyip bırakın. Dosyalar sadece bu bilgisayarda işlenir.")
        self.drop_hint.setObjectName("hint")
        self.drop_hint.setContentsMargins(14, 6, 14, 10)
        self.drop_hint.setWordWrap(True)
        left.bl.addWidget(self.drop_hint)
        split.addWidget(left)

        seg = QWidget()
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        self.segg = QButtonGroup(self)
        for i, (g, tip) in enumerate((("image", "Etiket ve kontrol listesi"), ("list", "Bulgu tablosu"))):
            b = QPushButton()
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setToolTip(tip)
            b.setIcon(icon(g, C["title"], 16))
            b.clicked.connect(lambda _=False, i=i: self.view.setCurrentIndex(i))
            self.segg.addButton(b)
            sl.addWidget(b)
        right = Card("Etiket Önizleme & Denetim", "eye", [seg], pad=14)
        self.view = QStackedWidget()
        v0 = QWidget()
        v0l = QVBoxLayout(v0)
        v0l.setContentsMargins(0, 0, 0, 0)
        self.dhead = QLabel("<span style='color:#8a94a8'>Denetim sonuçları burada görünür. Hatalı yerler etiket üzerinde kırmızı (uyarılar turuncu) numaralı kutularla işaretlenir.</span>")
        self.dhead.setWordWrap(True)
        v0l.addWidget(self.dhead)
        self.img = ScaledImage()
        v0l.addWidget(self.img)
        self.cats = {}
        for c in CATEGORIES:
            r = CheckRow(c)
            self.cats[c] = r
            v0l.addWidget(r)
        v0l.addStretch(1)
        self.view.addWidget(scroll_of(v0))
        v1 = QWidget()
        v1l = QVBoxLayout(v1)
        v1l.setContentsMargins(0, 0, 0, 0)
        self.payload = QLabel()
        self.payload.setWordWrap(True)
        self.payload.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.payload.setStyleSheet("font-family:Consolas;font-size:11px;color:#33415c;background:#f5f7fb;border-radius:6px;padding:6px;")
        v1l.addWidget(self.payload)
        self.ftable = QTableWidget(0, 6)
        self.ftable.setHorizontalHeaderLabels(["No", "Seviye", "Alan", "Şartname", "Açıklama", "Beklenen / Bulunan"])
        self.ftable.verticalHeader().setVisible(False)
        self.ftable.setWordWrap(True)
        self.ftable.horizontalHeader().setStretchLastSection(True)
        v1l.addWidget(self.ftable, 1)
        self.view.addWidget(v1)
        right.bl.addWidget(self.view, 1)
        foot = QHBoxLayout()
        self.score_ic = QLabel()
        self.score = QLabel()
        self.score.setStyleSheet("font-size:16px;font-weight:700;color:%s;" % C["title"])
        foot.addWidget(self.score, 1)
        self.rep_btn = button("Rapor PDF", "doc", slot=self.save_report)
        self.rep_btn.setEnabled(False)
        foot.addWidget(self.rep_btn)
        self.run_btn = button("Denetimi Başlat", "play", primary=True, slot=self.run)
        self.run_btn.setMinimumHeight(40)
        foot.addWidget(self.run_btn)
        right.bl.addLayout(foot)
        right.setMinimumWidth(460)
        split.addWidget(right)
        split.setSizes([760, 600])
        lay.addWidget(split, 1)
        self.steps = StepBar(["Bilgi Girişi", "Etiket Yükleme", "Otomatik Denetim", "Raporlama"])
        lay.addWidget(self.steps)
        self.status = QLabel()
        self.status.setObjectName("hint")
        lay.addWidget(self.status)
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
                self.entries.append({"path": p, "status": "pending", "result": None, "at": None})
                have.add(p)
                n += 1
        if n:
            toast("%d dosya eklendi – denetim bekliyor" % n)
        self.render_list()

    def pick(self):
        self.add_files(open_dialog(self, "Etiketler (*.pdf *.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff)", multi=True))

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Etiket klasörü", SETTINGS.value("last_dir", os.path.expanduser("~")))
        if d:
            SETTINGS.setValue("last_dir", d)
            self.add_files([os.path.join(d, f) for f in sorted(os.listdir(d))])

    def clear_files(self):
        self.entries = []
        self.render_list()
        self.show_detail(-1)

    # ------------------------------------------------------------ liste
    def visible_entries(self):
        k = self.pills.current
        return [e for e in self.entries if k == "all" or e["status"] == k]

    def render_list(self):
        counts = {"all": len(self.entries), "pending": 0, "ok": 0, "err": 0}
        for e in self.entries:
            counts[e["status"]] += 1
        for k, card in self.kpi.items():
            card.set_value(counts[k])
        self.pills.set_counts(counts)
        vis = self.visible_entries()
        self.table.setRowCount(len(vis))
        for i, e in enumerate(vis):
            r = e["result"]
            name = os.path.basename(e["path"])
            if r and (r.get("page", 1) > 1 or r.get("index", 1) > 1):
                name += "  (s.%s #%s)" % (r["page"], r["index"])
            f = (r or {}).get("fields") or {}
            vals = [name, f.get("part", ""), f.get("supplier", ""), f.get("serial", ""), TYPE_TR.get((r or {}).get("label_type"), ""),
                    e["at"].strftime("%d.%m.%Y %H:%M") if e["at"] else "-"]
            for c, v in enumerate(vals):
                it = ro_item(v)
                if c == 0:
                    it.setIcon(icon("doc", C["muted"], 16))
                    it.setToolTip(e["path"])
                self.table.setItem(i, c, it)
            st = {"pending": ("● İnceleniyor" if self._thread and self._thread.isRunning() else "● Bekliyor", C["warn"]),
                  "ok": ("● Uygun", C["ok"]), "err": ("● Hatalı", C["err"])}[e["status"]]
            it = ro_item(st[0], fg=st[1], bold=True)
            if r:
                it.setToolTip("%d hata, %d uyarı" % (r.get("nErr", 0), r.get("nWarn", 0)))
            self.table.setItem(i, 6, it)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        running = bool(self._thread and self._thread.isRunning())
        self.steps.set_active(0 if not self.entries else (2 if running else (1 if counts["pending"] else 3)))
        self.rep_btn.setEnabled(any(e["result"] for e in self.entries) and not running)

    # ------------------------------------------------------------ denetim
    def run(self):
        if not self.entries:
            return toast("Önce denetlenecek etiket ekleyin")
        files = []
        for e in self.entries:
            if e["path"] not in files:
                files.append(e["path"])
        self.opts = {"std": self.std.currentData(), "region": self.region.currentData(), "dpi": int(self.dpi.currentText().split()[0]),
                     "imageDpi": self.idpi.value()}
        self.run_btn.setEnabled(False)
        self.status.setText("Başlıyor…")
        self._files = files
        self._thread = QThread(self)
        self._worker = Worker(files, self.opts)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.status.connect(self.status.setText)
        self._worker.done.connect(self.finished)
        self._worker.failed.connect(lambda m: (self.status.setText("Hata: " + m), self.run_btn.setEnabled(True)))
        self._worker.done.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.start()
        self.render_list()

    def finished(self, results):
        now = _dt.datetime.now()
        by_file = {}
        for r in results:
            by_file.setdefault(r["source"], []).append(r)
        new = []
        for p in self._files:
            for r in by_file.get(os.path.basename(p), []):
                new.append({"path": p, "status": "ok" if r["ok"] else "err", "result": r, "at": now})
        self.entries = new
        self.run_btn.setEnabled(True)
        self._thread = None
        bad = sum(1 for r in results if not r["ok"])
        self.status.setText("%d etiket denetlendi – %d uygun değil, toplam %d hata, %d uyarı" % (
            len(results), bad, sum(r["nErr"] for r in results), sum(r["nWarn"] for r in results)))
        try:
            self.store.add_check({"files": len(self._files), "total": len(results), "ok": len(results) - bad, "err": bad})
        except Exception:
            pass
        self.render_list()
        if self.table.rowCount():
            self.table.setCurrentCell(0, 0)
            self.show_detail(0)
        self.checked.emit(results)

    def show_detail(self, i):
        vis = self.visible_entries()
        if i < 0 or i >= len(vis) or not vis[i]["result"]:
            for r in self.cats.values():
                r.set_state(None)
            self.img.set_pixmap(None)
            if 0 <= i < len(vis):
                self.dhead.setText("<b>%s</b><br><span style='color:#8a94a8'>Denetim bekliyor – <i>Denetimi Başlat</i>'a basın.</span>" % esc(os.path.basename(vis[i]["path"])))
            self.score.setText("")
            self.payload.setText("")
            self.ftable.setRowCount(0)
            return
        r = vis[i]["result"]
        meta = " • ".join(x for x in [STANDARDS[r["std"]]["name"] if r.get("std") in STANDARDS else "",
                                       "Ölçülen: %.1f × %.1f mm" % tuple(r["size_mm"]) if r.get("size_mm") else "",
                                       "%d dpi (%s)" % (round(r["ppi"]), r["ppiSrc"]) if r.get("ppi") else "",
                                       "Bölge: " + REGION_NAMES.get(r.get("region"), "-") if r.get("region") else ""] if x)
        col = C["ok"] if r["ok"] else C["err"]
        self.dhead.setText("<b style='color:%s;font-size:15px'>%s</b> &nbsp; %s s.%s #%s<br><small style='color:#5b667a'>%s</small>" % (
            col, "UYGUN" if r["ok"] else "UYGUN DEĞİL", esc(r["source"]), r["page"], r["index"], esc(meta)))
        self.img.set_pixmap(pil_to_pixmap(r["annot"]) if r.get("annot") is not None else None)
        ok = 0
        for c, row in self.cats.items():
            e = sum(1 for f in r["findings"] if f.get("cat") == c and f["sev"] == HATA)
            w = sum(1 for f in r["findings"] if f.get("cat") == c and f["sev"] != HATA)
            if e:
                row.set_state("err", "%d hata" % e)
            elif w:
                row.set_state("warn", "%d uyarı" % w)
                ok += 1
            else:
                row.set_state("ok")
                ok += 1
        self.score.setText("%d/%d kontrol başarılı" % (ok, len(self.cats)))
        self.payload.setText("QR: " + readable(r["payload"]) if r.get("payload") else "QR okunamadı")
        rows = []
        for f in r["findings"]:
            rows.append(([f["no"], f["sev"], f["field"], f["ref"], f["msg"], "%s  →  %s" % (f["expected"], f["found"]) if f["expected"] or f["found"] else ""],
                         ("#fde8e8", C["err"]) if f["sev"] == HATA else ("#fff3dd", C["warn"])))
        if not r["findings"]:
            rows.append((["", "", "", "", "Bulgu yok – etiket denetlenen kurallara uygun.", ""], ("#ffffff", C["ok"])))
        for x in r["infos"]:
            rows.append((["", "BİLGİ", "", "", x, ""], ("#f7f8fb", C["muted"])))
        self.ftable.setRowCount(len(rows))
        for ri, (row, (bg, fg)) in enumerate(rows):
            for c, v in enumerate(row):
                self.ftable.setItem(ri, c, ro_item(v, bg, fg if c <= 1 or row[1] in ("", "BİLGİ") else C["text"], bold=c <= 1))
        self.ftable.resizeColumnsToContents()
        self.ftable.setColumnWidth(4, min(420, max(240, self.ftable.columnWidth(4))))
        self.ftable.resizeRowsToContents()

    def save_report(self):
        results = [e["result"] for e in self.entries if e["result"]]
        if not results:
            return
        path = save_dialog(self, "GTL_Denetim_%s.pdf" % _dt.datetime.now().strftime("%Y%m%d_%H%M"), "PDF (*.pdf)")
        if not path:
            return
        self.status.setText("Rapor hazırlanıyor…")
        try:
            pdf = checker.build_report(results, self.opts or {"std": "auto", "region": "auto"}, sorted({e["path"] for e in self.entries}))
        except Exception as e:
            self.status.setText("Rapor oluşturulamadı: %s" % e)
            return
        if write_file(self, path, pdf):
            self.status.setText("Rapor kaydedildi: " + os.path.basename(path))
            self.steps.set_active(4)
            open_path(path)
