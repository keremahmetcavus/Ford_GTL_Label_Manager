"""Ortak arayüz yardımcıları: diyaloglar, bildirim, tablo öğeleri."""
from __future__ import annotations

import html
import os

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

esc = html.escape
SETTINGS = QSettings("FordGTL", "LabelManager")


def dialog(parent, title, body_html, buttons, wide=False, widget=None):
    """Butonlar: [(id, etiket, birincil_mi)]. Basılan butonun id'sini döndürür (kapatılırsa ilk buton)."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    if body_html:
        tb = QTextBrowser()
        tb.setOpenExternalLinks(False)
        tb.setHtml(body_html)
        tb.setMinimumWidth(900 if wide else 480)
        tb.setMinimumHeight(140)
        doc_h = int(tb.document().size().height()) + 30
        tb.setMinimumHeight(min(max(140, doc_h), 520))
        lay.addWidget(tb)
    if widget is not None:
        lay.addWidget(widget)
    row = QHBoxLayout()
    row.addStretch(1)
    result = {"id": buttons[0][0] if buttons else None}
    for bid, label, primary in buttons:
        b = QPushButton(label)
        if primary:
            b.setDefault(True)
            b.setProperty("primary", True)

        def click(_=False, bid=bid):
            result["id"] = bid
            d.accept()
        b.clicked.connect(click)
        row.addWidget(b)
    lay.addLayout(row)
    if wide:
        d.resize(980, d.sizeHint().height())
    d.exec()
    return result["id"]


def info(parent, title, msg_html):
    dialog(parent, title, "<p>%s</p>" % msg_html, [("ok", "Tamam", True)])


def ask(parent, title, msg_html, yes="Evet", no="Hayır") -> bool:
    return dialog(parent, title, "<p>%s</p>" % msg_html, [("no", no, False), ("yes", yes, True)]) == "yes"


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet("background:#222;color:#fff;padding:9px 14px;border-radius:6px;")
        self.hide()
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.hide)

    def show_msg(self, msg, ms=3500):
        self.setText(msg)
        self.adjustSize()
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 24)
        self.raise_()
        self.show()
        self._t.start(ms)


_toast: Toast | None = None


def set_toast(t: Toast):
    global _toast
    _toast = t


def toast(msg, ms=3500):
    if _toast:
        _toast.show_msg(msg, ms)


class Busy:
    def __init__(self, msg=""):
        self.msg = msg

    def __enter__(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        return self

    def __exit__(self, *a):
        QApplication.restoreOverrideCursor()


def ro_item(text, bg=None, fg=None, bold=False):
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    if bg:
        it.setBackground(QColor(bg))
    if fg:
        it.setForeground(QColor(fg))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


def report_table(headers, rows, row_colors=None):
    t = QTableWidget(len(rows), len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    for r, row in enumerate(rows):
        bg = row_colors[r] if row_colors else None
        for c, v in enumerate(row):
            t.setItem(r, c, ro_item(v, bg))
    t.resizeColumnsToContents()
    t.horizontalHeader().setStretchLastSection(True)
    t.setWordWrap(True)
    t.resizeRowsToContents()
    t.setMinimumHeight(min(520, 40 + 26 * len(rows)))
    return t


def check_list(items):
    """[(etiket, arka_plan)] -> işaretlenebilir liste."""
    lw = QListWidget()
    for text, bg in items:
        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked)
        if bg:
            it.setBackground(QColor(bg))
        lw.addItem(it)
    lw.setMinimumHeight(min(480, 40 + 28 * len(items)))
    return lw


def pixmap_from_png(data: bytes) -> QPixmap:
    pm = QPixmap()
    pm.loadFromData(data, "PNG")
    return pm


def save_dialog(parent, default_name, filt):
    d = SETTINGS.value("last_dir", os.path.join(os.path.expanduser("~"), "Documents"))
    path, _ = QFileDialog.getSaveFileName(parent, "Kaydet", os.path.join(d, default_name), filt)
    if path:
        SETTINGS.setValue("last_dir", os.path.dirname(path))
    return path


def open_dialog(parent, filt, multi=False):
    d = SETTINGS.value("last_dir", os.path.join(os.path.expanduser("~"), "Documents"))
    if multi:
        paths, _ = QFileDialog.getOpenFileNames(parent, "Aç", d, filt)
        if paths:
            SETTINGS.setValue("last_dir", os.path.dirname(paths[0]))
        return paths
    path, _ = QFileDialog.getOpenFileName(parent, "Aç", d, filt)
    if path:
        SETTINGS.setValue("last_dir", os.path.dirname(path))
    return path


def write_file(parent, path, data: bytes) -> bool:
    try:
        with open(path, "wb") as fh:
            fh.write(data)
        return True
    except OSError as e:
        info(parent, "Kaydedilemedi", esc(str(e)))
        return False


def open_path(path):
    try:
        os.startfile(path)  # type: ignore[attr-defined]
    except Exception:
        pass


def scroll_of(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(widget)
    return sa


def checkbox(text="", checked=False) -> QCheckBox:
    c = QCheckBox(text)
    c.setChecked(checked)
    return c
