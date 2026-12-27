"""Tasarım dili: koyu lacivert yan menü, beyaz kartlar, KPI kutuları, hap filtreler, adım çubuğu."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QDir, QEvent, QModelIndex, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QPushButton, QSizePolicy, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

C = {
    "navy": "#0b2a5b", "navy2": "#0d3a7e", "primary": "#1559d6", "primary_d": "#0f47b0", "bg": "#f3f5f9",
    "card": "#ffffff", "line": "#e3e7ef", "text": "#14213d", "muted": "#5b667a", "title": "#0b1f44",
    "ok": "#2e9e5b", "ok_bg": "#e6f5ec", "warn": "#e8930c", "warn_bg": "#fff3dd", "err": "#d93b3b", "err_bg": "#fde8e8",
    "info_bg": "#e8effd",
}

ICON_FONT = "Segoe MDL2 Assets"
# Stil sayfasındaki url(ui:...) görselleri; arama öneki, klasör yolunda boşluk / Türkçe karakter olsa da çalışır
QDir.addSearchPath("ui", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "ui"))
GLYPH = {
    "home": "", "dashboard": "", "tag": "", "check": "", "checkcircle": "", "data": "",
    "chart": "", "settings": "", "add": "", "import": "", "export": "", "download": "",
    "upload": "", "search": "", "filter": "", "print": "", "eye": "", "doc": "",
    "edit": "\ue70f", "delete": "", "copy": "", "refresh": "", "warn": "", "error": "", "clock": "",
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


class PopupDelegate(QStyledItemDelegate):
    """Açılan liste satırı: üzerinde açık gri, seçili satır açık mavi + onay işareti (combo verilirse)."""
    ROW = 30

    def __init__(self, parent=None, combo=None):
        super().__init__(parent)
        self.combo = combo

    def sizeHint(self, option, index):
        w = option.fontMetrics.horizontalAdvance(str(index.data() or ""))
        return QSize(w + (33 if self.combo else 18), self.ROW)

    def paint(self, p, option, index):
        r = option.rect
        chosen = self.combo is not None and index.row() == self.combo.currentIndex()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if chosen or option.state & QStyle.State_Selected:
            p.setBrush(QColor(C["info_bg"] if chosen else "#eef2f8"))
            p.drawRoundedRect(QRectF(r).adjusted(0, 1, 0, -1), 5, 5)
        p.setPen(QColor(C["primary_d"] if chosen else C["text"]))
        p.setFont(option.font)
        tr = r.adjusted(9, 0, -24 if self.combo else -9, 0)
        p.drawText(tr, Qt.AlignVCenter | Qt.AlignLeft, option.fontMetrics.elidedText(str(index.data() or ""), Qt.ElideRight, tr.width()))
        hint = index.data(Combo.HINT)
        if hint:
            p.setPen(QColor(C["muted"]))
            p.drawText(tr.adjusted(38, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, str(hint))
            p.setPen(QColor(C["primary_d"] if chosen else C["text"]))
        if chosen:
            f = QFont(ICON_FONT)
            f.setPixelSize(12)
            p.setFont(f)
            p.drawText(r.adjusted(0, 0, -9, 0), Qt.AlignVCenter | Qt.AlignRight, GLYPH["check"])
        p.restore()


class Combo(QComboBox):
    """Açılır kutu ("Sade" tasarım): liste kutunun altında ayrı, yuvarlak köşeli kart olarak açılır.

    Uygulamadaki tüm açılır kutular bu sınıftan kurulur. Liste ilk açılışta hazırlanır (sayfa kurulumu yavaşlamasın).
    """
    HINT = Qt.UserRole + 7  # satırın sağında soluk açıklama (isteğe bağlı)
    GAP = 4
    MAX_ROWS = 12

    def _setup_popup(self):
        v = QListView()
        v.setObjectName("comboPopup")
        v.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setView(v)
        self.setItemDelegate(PopupDelegate(self, self))
        box = v.parentWidget()
        box.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        box.setFrameShape(QFrame.NoFrame)
        box.setContentsMargins(0, 0, 0, 0)
        box.layout().setContentsMargins(0, 0, 0, 0)
        box.setAttribute(Qt.WA_TranslucentBackground)  # yuvarlak köşelerin dışı saydam
        QApplication.setEffectEnabled(Qt.UI_AnimateCombo, False)  # açılma canlandırması saydam pencerede iz bırakıyor

    def showPopup(self):
        if self.view().objectName() != "comboPopup":
            self._setup_popup()
        super().showPopup()
        v = self.view()
        box = v.window()
        if box is self.window() or not self.count():
            return
        area = self.screen().availableGeometry()
        w = min(max(self.width(), v.sizeHintForColumn(0) + 10 + (10 if self.count() > self.MAX_ROWS else 0)), area.width())
        h = min(self.count(), self.MAX_ROWS) * PopupDelegate.ROW + 10
        top = self.mapToGlobal(QPoint(0, 0))
        y = top.y() + self.height() + self.GAP
        if y + h > area.bottom() and top.y() - self.GAP - h >= area.top():
            y = top.y() - self.GAP - h  # altta yer yoksa üstte aç
        x = max(area.left(), min(top.x(), area.right() - w + 1))
        box.setGeometry(QRect(x, y, w, h))
        box.layout().activate()
        v.scrollTo(self.model().index(self.currentIndex(), self.modelColumn()), QListView.PositionAtCenter)


def style_completer(comp):
    """Yazarken çıkan öneri listesi, açılır kutu listesiyle aynı görünür."""
    v = comp.popup()
    v.setObjectName("completerPopup")
    v.setItemDelegate(PopupDelegate(v))


class SearchDelegate(QStyledItemDelegate):
    """Arama listesi satırı: kod + soluk açıklama; UserRole'ü boş satır bilgi notudur."""

    def sizeHint(self, option, index):
        return QSize(100, 32 if index.data(Qt.UserRole) else 26)

    def paint(self, p, option, index):
        r, code, name = option.rect, index.data(Qt.UserRole), str(index.data(Qt.UserRole + 1) or "")
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        fm = option.fontMetrics
        if not code:
            p.setFont(option.font)
            p.setPen(QColor(C["muted"]))
            p.drawText(r.adjusted(9, 0, -9, 0), Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideRight, r.width() - 18))
            p.restore()
            return
        chosen = code == self.parent().property("current")
        if chosen or option.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["info_bg"] if chosen else "#eef2f8"))
            p.drawRoundedRect(QRectF(r).adjusted(3, 1, -3, -1), 5, 5)
        f = QFont(option.font)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(C["primary_d"] if chosen else C["text"]))
        p.drawText(r.adjusted(11, 0, -9, 0), Qt.AlignVCenter | Qt.AlignLeft, code)
        x = 11 + p.fontMetrics().horizontalAdvance(code) + 12
        p.setFont(option.font)
        p.setPen(QColor(C["muted"]))
        p.drawText(r.adjusted(x, 0, -9, 0), Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideRight, r.width() - x - 9))
        p.restore()


class SearchBox(QLineEdit):
    """Aramalı alan (search help): tıklayınca tanımlı kayıtlar altında listelenir, yazdıkça kod ve açıklamada arar.

    source(metin) → [(kod, açıklama)]; kodu boş satır bilgi notu olarak (seçilemez) gösterilir. Serbest kod yazılabilir.
    """
    picked = Signal(str)

    def __init__(self, text="", source=None):
        super().__init__(text)
        self.source = source
        self._closed = 0.0
        self._model = QStandardItemModel(self)
        self.comp = QCompleter(self._model, self)
        self.comp.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.comp.setMaxVisibleItems(10)
        self.comp.setWidget(self)
        v = self.comp.popup()
        v.setObjectName("completerPopup")
        v.setItemDelegate(SearchDelegate(v))
        v.installEventFilter(self)
        self.comp.activated[QModelIndex].connect(self._pick)
        self.addAction(QIcon("ui:down.png"), QLineEdit.TrailingPosition).triggered.connect(self.open_list)
        self.textEdited.connect(lambda _: self._show(self.text()))

    def _pick(self, ix):
        code = ix.data(Qt.UserRole)
        if code:
            self.setText(code)
            self.picked.emit(code)

    def _show(self, q):
        rows = self.source(q.strip().upper()) if self.source and not self.isReadOnly() else []
        v = self.comp.popup()
        if not rows:
            return v.hide()
        self._model.clear()
        for code, name in rows:
            it = QStandardItem(code or name)
            it.setData(code, Qt.UserRole)
            it.setData(name, Qt.UserRole + 1)
            it.setEnabled(bool(code))
            self._model.appendRow(it)
        v.setProperty("current", self.text().strip().upper())
        r = self.rect()
        r.setWidth(max(r.width(), 340))
        self.comp.complete(r)

    def open_list(self):
        """Tüm uygun kayıtları listeler (alandaki metinden bağımsız)."""
        if self.isEnabled() and time.monotonic() - self._closed > 0.2:  # açık listeyi kapatan tıklama yeniden açmasın
            self.setFocus()
            self._show("")

    def eventFilter(self, o, e):
        if e.type() == QEvent.Hide and o is self.comp.popup():
            self._closed = time.monotonic()
        return super().eventFilter(o, e)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if e.button() == Qt.LeftButton and self.cursor().shape() == Qt.IBeamCursor:
            QTimer.singleShot(0, self.open_list)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_F4) and not self.comp.popup().isVisible():
            return self.open_list()
        super().keyPressEvent(e)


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
QPushButton#rowbtn { padding: 0; border: 1px solid transparent; background: transparent; border-radius: 6px; }
QPushButton#rowbtn[act="edit"]:hover { background: %(info_bg)s; border-color: %(primary)s; }
QPushButton#rowbtn[act="eye"]:hover { background: %(ok_bg)s; border-color: %(ok)s; }
QPushButton#rowbtn[act="copy"]:hover { background: %(warn_bg)s; border-color: %(warn)s; }
QPushButton#rowbtn[act="delete"]:hover { background: %(err_bg)s; border-color: %(err)s; }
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
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 26px; border: 0; background: transparent; }
QComboBox::down-arrow { image: url(ui:down.png); width: 10px; height: 10px; }
QComboBox::down-arrow:on { image: url(ui:up.png); }
QComboBox::down-arrow:disabled { image: url(ui:down_off.png); }
QComboBox { combobox-popup: 0; }
QComboBox:hover { border-color: #8b97ab; }
QComboBox:focus, QComboBox:on { border-color: %(primary)s; }
QComboBox:disabled { background: %(bg)s; color: #9aa3b2; border-color: %(line)s; }
QComboBox[invalid="true"] { border-color: %(err)s; }
QListView#comboPopup, QListView#completerPopup { background: #ffffff; border: 1px solid #d5dceb; padding: 4px; outline: 0; }
QListView#comboPopup { border-radius: 8px; }
QListView#completerPopup { padding: 0; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { subcontrol-origin: border; width: 24px; border: 0; background: transparent; }
QAbstractSpinBox::up-button { subcontrol-position: top right; margin: 1px 1px 0 0; border-top-right-radius: 5px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; margin: 0 1px 1px 0; border-bottom-right-radius: 5px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: #e8effd; }
QAbstractSpinBox::up-arrow { image: url(ui:up.png); width: 10px; height: 10px; }
QAbstractSpinBox::down-arrow { image: url(ui:down.png); width: 10px; height: 10px; }
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off { image: url(ui:up_off.png); }
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off { image: url(ui:down_off.png); }
QListWidget { border: 0; background: transparent; }
#stepbar { background: #ffffff; border: 1px solid %(line)s; border-radius: 12px; }
#stepNum { border-radius: 15px; background: #ffffff; border: 2px solid #9aa6bb; color: #5b667a; font-weight: 700; }
#stepNum[active="true"] { background: %(primary)s; border-color: %(primary)s; color: white; }
#stepNum[done="true"] { background: %(ok)s; border-color: %(ok)s; color: white; }
#stepText { font-size: 15px; color: %(text)s; }
#hint { color: %(muted)s; font-size: 12px; }
QScrollBar { background: transparent; border: 0; margin: 0; }
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle { background: #c3cbd9; border-radius: 3px; margin: 2px; }
QScrollBar::handle:hover, QScrollBar::handle:pressed { background: #8b97ab; }
QScrollBar::handle:vertical { min-height: 32px; }
QScrollBar::handle:horizontal { min-width: 32px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: transparent; border: 0; }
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
