"""Tasarım dili: koyu lacivert yan menü, beyaz kartlar, KPI kutuları, hap filtreler, adım çubuğu."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

C = {
    "navy": "#0b2a5b", "navy2": "#0d3a7e", "primary": "#1559d6", "primary_d": "#0f47b0", "bg": "#f3f5f9",
    "card": "#ffffff", "line": "#e3e7ef", "text": "#14213d", "muted": "#5b667a", "title": "#0b1f44",
    "ok": "#2e9e5b", "ok_bg": "#e6f5ec", "warn": "#e8930c", "warn_bg": "#fff3dd", "err": "#d93b3b", "err_bg": "#fde8e8",
    "info_bg": "#e8effd",
}

ICON_FONT = "Segoe MDL2 Assets"
GLYPH = {
    "home": "", "dashboard": "", "tag": "", "check": "", "checkcircle": "", "data": "",
    "chart": "", "settings": "", "add": "", "import": "", "export": "", "download": "",
    "upload": "", "search": "", "filter": "", "print": "", "eye": "", "doc": "",
    "delete": "", "copy": "", "refresh": "", "warn": "", "error": "", "clock": "",
    "image": "", "list": "", "save": "", "folder": "", "play": "", "user": "",
    "chevron": "", "history": "", "qr": "", "barcode": "", "clear": "", "undo": "",
    "package": "", "certificate": "", "shield": "", "globe": "", "ruler": "", "info": "",
}


def icon(name: str, color: str = C["text"], size: int = 18) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont(ICON_FONT)
    f.setPixelSize(int(size * 1.5))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size * 2, size * 2), Qt.AlignCenter, GLYPH.get(name, "?"))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def icon_css(px: int) -> str:
    # Uygulama stil sayfası font-family'yi ezdiği için ikon fontu da stil sayfasıyla verilir
    return "font-family:'%s';font-size:%dpx;" % (ICON_FONT, px)


def glyph_label(name: str, color: str, px: int = 20) -> QLabel:
    l = QLabel(GLYPH.get(name, "?"))
    l.setStyleSheet("QLabel{%scolor:%s;background:transparent;}" % (icon_css(px), color))
    return l


class ScaledImage(QLabel):
    """Genişliğe göre ölçeklenen görüntü (önizleme / işaretli etiket)."""

    def __init__(self, bg="#eef2f8"):
        super().__init__()
        self._pm = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setStyleSheet("QLabel{background:%s;border-radius:10px;padding:8px;}" % bg)

    def set_pixmap(self, pm):
        self._pm = pm
        self._rescale()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def _rescale(self):
        if self._pm is None or self._pm.isNull():
            self.clear()
            self.setFixedHeight(140)
            return
        w = max(100, self.width() - 20)
        pm = self._pm.scaledToWidth(w, Qt.SmoothTransformation)
        self.setPixmap(pm)
        h = min(pm.height() + 20, 900)
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)
            p = self.parentWidget()
            if p is not None and p.layout() is not None:
                p.layout().activate()


STYLE = """
* { font-family: 'Segoe UI'; }
QWidget { color: %(text)s; }
QMainWindow, #content, #page { background: %(bg)s; }
QScrollArea { background: transparent; border: 0; }
QScrollArea > QWidget > QWidget { background: transparent; }
#sidebar { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %(navy)s, stop:1 #08224d); }
#brand { background: #ffffff; }
#navbtn { color: #dfe7f5; background: transparent; border: 0; border-radius: 8px; padding: 11px 14px; text-align: left; font-size: 15px; }
#navbtn:hover { background: rgba(255,255,255,0.08); }
#navbtn:checked { background: %(primary)s; color: #ffffff; font-weight: 600; }
#topbar { background: #ffffff; border-bottom: 1px solid %(line)s; }
#crumb { color: %(muted)s; font-size: 14px; }
#crumbActive { color: %(title)s; font-size: 14px; font-weight: 600; }
#search { border: 1px solid %(line)s; border-radius: 8px; padding: 7px 10px; background: #f8f9fc; min-width: 280px; }
#avatar { background: %(navy)s; color: white; border-radius: 16px; font-weight: 700; }
#pageTitle { font-size: 26px; font-weight: 700; color: %(title)s; }
#pageSub { font-size: 14px; color: %(muted)s; }
#card { background: %(card)s; border: 1px solid %(line)s; border-radius: 12px; }
#cardTitle { font-size: 16px; font-weight: 700; color: %(title)s; }
#cardHead { border-bottom: 1px solid %(line)s; }
#kpiTitle { font-size: 14px; color: %(text)s; }
#kpiValue { font-size: 28px; font-weight: 700; color: %(title)s; }
QPushButton { padding: 8px 14px; border: 1px solid #c9d2e3; background: #ffffff; border-radius: 8px; font-size: 13px; }
QPushButton:hover { background: #f2f5fb; }
QPushButton:disabled { color: #9aa3b2; }
QPushButton[primary="true"] { background: %(primary)s; color: #ffffff; border-color: %(primary)s; font-weight: 600; }
QPushButton[primary="true"]:hover { background: %(primary_d)s; }
QPushButton[primary="true"]:disabled { background: #9db6e8; border-color: #9db6e8; }
QPushButton[outline="true"] { border: 1px solid %(primary)s; color: %(title)s; font-weight: 600; }
QPushButton#pill { border-radius: 16px; padding: 6px 16px; background: #eef1f6; border: 0; color: %(text)s; font-size: 13px; }
QPushButton#pill:checked { background: %(title)s; color: white; font-weight: 600; }
QPushButton#seg { border-radius: 6px; padding: 5px 8px; }
QPushButton#seg:checked { background: %(primary)s; border-color: %(primary)s; }
QTableWidget { background: #ffffff; border: 0; gridline-color: #edf0f5; selection-background-color: #dbe6fb; selection-color: %(text)s; }
QHeaderView::section { background: #f5f7fb; color: %(title)s; padding: 8px 6px; border: 0; border-bottom: 1px solid %(line)s; font-weight: 600; font-size: 12px; }
QTableCornerButton::section { background: #f5f7fb; border: 0; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { padding: 6px 8px; border: 1px solid #c9d2e3; border-radius: 6px; background: #ffffff; }
QTableWidget QLineEdit, QTableWidget QComboBox { border: 0; border-radius: 0; padding: 2px; }
QListWidget { border: 0; background: transparent; }
#stepbar { background: #ffffff; border: 1px solid %(line)s; border-radius: 12px; }
#stepNum { border-radius: 15px; background: #ffffff; border: 2px solid #9aa6bb; color: #5b667a; font-weight: 700; }
#stepNum[active="true"] { background: %(primary)s; border-color: %(primary)s; color: white; }
#stepNum[done="true"] { background: %(ok)s; border-color: %(ok)s; color: white; }
#stepText { font-size: 15px; color: %(text)s; }
#hint { color: %(muted)s; font-size: 12px; }
QToolTip { background: #14213d; color: white; border: 0; padding: 6px; }
""" % C


class Card(QFrame):
    """Başlıklı beyaz kart. head_right: başlığın sağına eklenecek widget'lar."""

    def __init__(self, title: str = "", glyph: str = "", head_right=None, pad: int = 14):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if title:
            head = QWidget()
            head.setObjectName("cardHead")
            hl = QHBoxLayout(head)
            hl.setContentsMargins(16, 12, 12, 12)
            if glyph:
                hl.addWidget(glyph_label(glyph, C["title"], 18))
            t = QLabel(title)
            t.setObjectName("cardTitle")
            hl.addWidget(t)
            self.title_label = t
            hl.addStretch(1)
            for w in head_right or []:
                hl.addWidget(w)
            self.head_layout = hl
            lay.addWidget(head)
        self.body = QWidget()
        self.body.setObjectName("cardBody")
        self.body.setStyleSheet("#cardBody{background:transparent;}")
        self.bl = QVBoxLayout(self.body)
        self.bl.setContentsMargins(pad, pad, pad, pad)
        self.bl.setSpacing(8)
        lay.addWidget(self.body, 1)


class KpiCard(QFrame):
    def __init__(self, glyph: str, color: str, tint: str, title: str):
        super().__init__()
        self.setObjectName("card")
        self.setMinimumHeight(96)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(16)
        circ = QLabel(GLYPH.get(glyph, "?"))
        circ.setFixedSize(60, 60)
        circ.setAlignment(Qt.AlignCenter)
        circ.setStyleSheet("QLabel{%sbackground:%s;color:%s;border-radius:30px;}" % (icon_css(26), tint, color))
        lay.addWidget(circ)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(title)
        t.setObjectName("kpiTitle")
        self.v = QLabel("0")
        self.v.setObjectName("kpiValue")
        col.addStretch(1)
        col.addWidget(t)
        col.addWidget(self.v)
        col.addStretch(1)
        lay.addLayout(col, 1)

    def set_value(self, v):
        self.v.setText(str(v))


def kpi_row(specs):
    """specs: [(anahtar, glyph, renk, zemin, başlık)] → (widget, {anahtar: KpiCard})."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(14)
    cards = {}
    for key, g, col, tint, title in specs:
        k = KpiCard(g, col, tint, title)
        cards[key] = k
        lay.addWidget(k, 1)
    return w, cards


def button(text: str, glyph: str = "", primary=False, outline=False, slot=None) -> QPushButton:
    b = QPushButton(text)
    if glyph:
        b.setIcon(icon(glyph, "#ffffff" if primary else C["title"], 16))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setProperty("primary", True)
    if outline:
        b.setProperty("outline", True)
    if slot:
        b.clicked.connect(slot)
    b.setCursor(Qt.PointingHandCursor)
    return b


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str, buttons=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("pageTitle")
        s = QLabel(subtitle)
        s.setObjectName("pageSub")
        s.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        for b in buttons or []:
            lay.addWidget(b, 0, Qt.AlignTop)


class PillBar(QWidget):
    changed = Signal(str)

    def __init__(self, items):
        """items: [(anahtar, etiket)]"""
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.group = QButtonGroup(self)
        self.btns = {}
        self.labels = dict(items)
        for i, (k, label) in enumerate(items):
            b = QPushButton(label)
            b.setObjectName("pill")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, k=k: self.changed.emit(k))
            self.group.addButton(b)
            self.btns[k] = b
            lay.addWidget(b)
        lay.addStretch(1)
        self.current = items[0][0]
        self.changed.connect(self._set)

    def _set(self, k):
        self.current = k

    def set_counts(self, counts: dict):
        for k, b in self.btns.items():
            b.setText("%s   %s" % (self.labels[k], counts.get(k, 0)) if k in counts else self.labels[k])

    def select(self, k):
        if k in self.btns:
            self.btns[k].setChecked(True)
            self.changed.emit(k)


class StepBar(QFrame):
    def __init__(self, steps):
        super().__init__()
        self.setObjectName("stepbar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 12, 24, 12)
        self.nums = []
        for i, s in enumerate(steps):
            n = QLabel(str(i + 1))
            n.setObjectName("stepNum")
            n.setFixedSize(30, 30)
            n.setAlignment(Qt.AlignCenter)
            t = QLabel(s)
            t.setObjectName("stepText")
            lay.addStretch(1)
            lay.addWidget(n)
            lay.addWidget(t)
            self.nums.append(n)
            if i < len(steps) - 1:
                lay.addStretch(1)
                a = QLabel("⟶")
                a.setStyleSheet("color:#8a94a8;font-size:22px;")
                lay.addWidget(a)
        lay.addStretch(1)

    def set_active(self, idx: int):
        for i, n in enumerate(self.nums):
            n.setProperty("active", i == idx)
            n.setProperty("done", i < idx)
            n.style().unpolish(n)
            n.style().polish(n)


class CheckRow(QWidget):
    """Kontrol listesi satırı: ✓ / ⚠ / ✗ simgesi + metin + sayı."""

    def __init__(self, text: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.ic = QLabel()
        self.ic.setFixedSize(26, 26)
        self.ic.setAlignment(Qt.AlignCenter)
        self.t = QLabel(text)
        self.t.setStyleSheet("font-size:14px;")
        self.n = QLabel()
        self.n.setStyleSheet("color:%s;font-size:12px;" % C["muted"])
        lay.addWidget(self.ic)
        lay.addWidget(self.t, 1)
        lay.addWidget(self.n)
        self.set_state(None)

    def set_state(self, state, note=""):
        css = icon_css(13)
        if state == "ok":
            self.ic.setText(GLYPH["check"])
            self.ic.setStyleSheet("QLabel{%sbackground:%s;color:white;border-radius:13px;}" % (css, C["ok"]))
        elif state == "warn":
            self.ic.setText(GLYPH["warn"])
            self.ic.setStyleSheet("QLabel{%sbackground:%s;color:%s;border-radius:13px;}" % (css, C["warn_bg"], C["warn"]))
        elif state == "err":
            self.ic.setText(GLYPH["clear"])
            self.ic.setStyleSheet("QLabel{%sbackground:%s;color:white;border-radius:13px;}" % (css, C["err"]))
        else:
            self.ic.setText("")
            self.ic.setStyleSheet("QLabel{background:#e8ebf1;border-radius:13px;}")
        self.n.setText(note)


def status_html(kind: str, text: str) -> str:
    col = {"ok": C["ok"], "warn": C["warn"], "err": C["err"], "pending": C["warn"]}.get(kind, C["muted"])
    return "<span style='color:%s'>●</span>&nbsp;<span style='color:%s;font-weight:600'>%s</span>" % (col, col, text)


def hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet("color:%s;" % C["line"])
    return f


def expanding(w):
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return w
