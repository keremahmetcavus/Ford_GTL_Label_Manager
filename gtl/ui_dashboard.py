"""Genel Bakış sayfası."""
from __future__ import annotations

import datetime as _dt

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QTableWidget, QVBoxLayout, QWidget

from .core import REGIONS, label_dims_mm
from .ui_common import ro_item
from .ui_other import local_time
from .ui_theme import C, Card, PageHeader, button, glyph_label, kpi_row

NEWS = [
    ("globe", "D1 bölgeye göre", "Avrupa & G.Amerika: ASN (N) + Code 128 • diğer bölgeler: Line Feed Loc 2 (20L)"),
    ("tag", "Seri DI ↔ etiket tipi", "Container S/3S • Master M/4S • Mixed 5S • Mixed-Master M/4S • ILVS G; QR'da tek seri DI"),
    ("qr", "Ford QR şablonu", "Zorunlu DI'lar değer yoksa boş bırakılarak yerinde tutulur; tekrar eden / tanımsız DI yok"),
    ("barcode", "1D seri barkodu", "Normalize (DI'sız) seri no • Mixed-Master: M/4S + seri no, ILVS: G + seri no (DI okunur satırda yok)"),
    ("package", "Mixed-Master", "Karışık yükün tamamı: parça no / miktar yok, QR'da P ve Q değersiz"),
    ("ruler", "Etiket boyutu", "Amerika, Asya-Pasifik, Afrika 4×6\" • Avrupa ve diğerleri 6×8\" / A5"),
    ("certificate", "Sertifikasyon gönderimi", "Her etiket ayrı PDF (raster ≥ 300 DPI), ad: Kod_Container / _Master / _MixedMaster"),
]


class DashboardPage(QWidget):
    def __init__(self, store, nav, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.store = store
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(16)
        lay.addWidget(PageHeader("Genel Bakış", "Ford GTL etiket oluşturma ve denetim süreçlerinin özeti.",
                                 [button("Etiket Denetle", "checkcircle", outline=True, slot=lambda: nav("check")),
                                  button("Yeni Etiket", "add", primary=True, slot=lambda: nav("labels"))]))
        kw, self.kpi = kpi_row([("today", "print", C["primary"], C["info_bg"], "Bugün Basılan"), ("total", "tag", C["title"], "#e8ebf3", "Toplam Basılan Etiket"),
                                ("ok", "checkcircle", C["ok"], C["ok_bg"], "Son Denetim – Uygun"), ("err", "warn", C["err"], C["err_bg"], "Son Denetim – Hatalı")])
        lay.addWidget(kw)
        grid = QGridLayout()
        grid.setSpacing(16)
        self.region_lbl = QLabel()
        self.region_lbl.setStyleSheet("font-size:13px;color:%s;" % C["muted"])
        quick = Card("Hızlı İşlemler", "play", [self.region_lbl])
        qr = QHBoxLayout()
        for text, g, key in (("Etiket Oluştur", "tag", "labels"), ("Etiket Denetle", "checkcircle", "check"), ("Ana Veri", "data", "master"),
                             ("Basım Geçmişi", "history", "hist"), ("Ayarlar", "settings", "set")):
            b = button(text, g, slot=lambda _=False, key=key: nav(key))
            b.setMinimumHeight(46)
            qr.addWidget(b)
        quick.bl.addLayout(qr)
        grid.addWidget(quick, 0, 0, 1, 2)
        jobs = Card("Son Basımlar", "print", [button("Tümü", "chevron", slot=lambda: nav("hist"))], pad=0)
        self.jobs = self._table(["Tarih", "PDF", "Etiket", "Seri aralığı"])
        jobs.bl.addWidget(self.jobs)
        grid.addWidget(jobs, 1, 0)
        chk = Card("Son Denetimler", "checkcircle", [button("Denetle", "chevron", slot=lambda: nav("check"))], pad=0)
        self.checks = self._table(["Tarih", "Dosya", "Etiket", "Uygun", "Hatalı"])
        chk.bl.addWidget(self.checks)
        grid.addWidget(chk, 1, 1)
        news = Card("2026 Standart ve Sertifikasyon – Uygulanan Kurallar", "info")
        ng = QGridLayout()
        ng.setSpacing(10)
        for i, (g, t, d) in enumerate(NEWS):
            w = QWidget()
            wl = QHBoxLayout(w)
            wl.setContentsMargins(0, 0, 0, 0)
            ic = glyph_label(g, C["primary"], 20)
            ic.setFixedWidth(30)
            wl.addWidget(ic)
            tx = QLabel("<b>%s</b><br><span style='color:#5b667a'>%s</span>" % (t, d))
            tx.setWordWrap(True)
            wl.addWidget(tx, 1)
            ng.addWidget(w, i // 2, i % 2)
        news.bl.addLayout(ng)
        grid.addWidget(news, 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(1, 1)
        lay.addLayout(grid, 1)
        self.render()

    @staticmethod
    def _table(headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(32)
        t.setShowGrid(False)
        t.horizontalHeader().setStretchLastSection(True)
        t.setMinimumHeight(180)
        return t

    def render(self):
        jobs = self.store.jobs()
        today = _dt.date.today().strftime("%d.%m.%Y")
        self.kpi["today"].set_value(sum(j.get("count", 0) for j in jobs if local_time(j.get("at", "")).startswith(today)))
        self.kpi["total"].set_value(sum(j.get("count", 0) for j in jobs))
        chks = self.store.checks()
        last = chks[0] if chks else {}
        self.kpi["ok"].set_value(last.get("ok", 0))
        self.kpi["err"].set_value(last.get("err", 0))
        s = self.store.settings
        W, H, _ = label_dims_mm(s)
        self.region_lbl.setText("Bölge: %s • Etiket %.1f × %.1f mm • %s" % (REGIONS.get(s.get("region", "EU"), REGIONS["EU"])[0], W, H,
                                                                       "A4" if s.get("page_mode", "a4") == "a4" else "etiket yazıcısı"))
        rows = []
        for j in jobs[:10]:
            ser = j.get("serials") or []
            rows.append([local_time(j.get("at", "")), j.get("file", ""), j.get("count", 0), ("%s … %s" % (ser[0], ser[-1])) if ser else ""])
        self._fill(self.jobs, rows)
        self._fill(self.checks, [[local_time(c.get("at", "")), c.get("files", 0), c.get("total", 0), c.get("ok", 0), c.get("err", 0)] for c in chks[:10]],
                   fg={3: C["ok"], 4: C["err"]})

    @staticmethod
    def _fill(t, rows, fg=None):
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                t.setItem(r, c, ro_item(v, fg=(fg or {}).get(c), bold=c in (fg or {})))
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)
