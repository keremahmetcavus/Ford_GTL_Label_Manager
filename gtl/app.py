"""Ford GTL Label Manager – ana pencere (yan menü + üst çubuk + sayfalar)."""
from __future__ import annotations

import getpass
import os
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .core import setup_fonts
from .store import Store
from .ui_check import CheckPage
from .ui_common import Toast, set_toast
from .ui_dashboard import DashboardPage
from .ui_labels import LabelsPage
from .ui_other import HistoryPage, MasterPage, SettingsPage
from .ui_theme import C, STYLE, glyph_label, icon

NAV = [("dash", "Genel Bakış", "dashboard", "Operasyon"), ("labels", "Etiket Oluştur", "tag", "Operasyon"),
       ("check", "Etiket Denetimi", "checkcircle", "Operasyon"), ("master", "Ana Veri", "data", "Veri"),
       ("hist", "Basım Geçmişi", "chart", "Raporlar"), ("set", "Ayarlar", "settings", "Sistem")]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Ford GTL Label Manager")
        self.store = Store()
        root = QWidget()
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        # ---- yan menü
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 16)
        sl.setSpacing(4)
        brand = QFrame()
        brand.setObjectName("brand")
        brand.setFixedHeight(68)
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(18, 0, 12, 0)
        logo = glyph_label("tag", C["primary"], 26)
        bl.addWidget(logo)
        bt = QLabel("<span style='font-size:17px;font-weight:800;color:%s'>GTL LABEL</span> <span style='font-size:17px;font-weight:300;color:%s'>CONTROL</span>" % (C["navy"], C["navy"]))
        bl.addWidget(bt, 1)
        sl.addWidget(brand)
        sl.addSpacing(18)
        self.navg = QButtonGroup(self)
        self.navbtn = {}
        for key, text, g, _ in NAV:
            b = QPushButton("   " + text)
            b.setObjectName("navbtn")
            b.setCheckable(True)
            b.setIcon(icon(g, "#ffffff", 20))
            b.setIconSize(QSize(22, 22))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, key=key: self.go(key))
            self.navg.addButton(b)
            self.navbtn[key] = b
            w = QWidget()
            wl = QHBoxLayout(w)
            wl.setContentsMargins(12, 0, 12, 0)
            wl.addWidget(b)
            sl.addWidget(w)
        sl.addStretch(1)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:rgba(255,255,255,0.25);margin:0 20px;")
        sl.addWidget(line)
        user = getpass.getuser() or "Kullanıcı"
        uw = QWidget()
        ul = QHBoxLayout(uw)
        ul.setContentsMargins(22, 12, 12, 0)
        ul.addWidget(glyph_label("user", "#ffffff", 22))
        ut = QLabel("<span style='color:white;font-size:14px;font-weight:600'>%s</span><br><span style='color:#b9c6df;font-size:12px'>Supplier Operations</span>" % user)
        ul.addWidget(ut, 1)
        sl.addWidget(uw)
        rl.addWidget(side)

        # ---- içerik
        content = QWidget()
        content.setObjectName("content")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(68)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(24, 0, 24, 0)
        tl.addWidget(glyph_label("home", C["title"], 18))
        self.crumb1 = QLabel()
        self.crumb1.setObjectName("crumb")
        self.crumb2 = QLabel()
        self.crumb2.setObjectName("crumbActive")
        tl.addWidget(QLabel("<span style='color:#8a94a8'>›</span>"))
        tl.addWidget(self.crumb1)
        tl.addWidget(QLabel("<span style='color:#8a94a8'>›</span>"))
        tl.addWidget(self.crumb2)
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Parça no veya seri no ara (basım geçmişi)…")
        self.search.addAction(icon("search", C["muted"], 16), QLineEdit.LeadingPosition)
        self.search.returnPressed.connect(self.global_search)
        tl.addWidget(self.search)
        tl.addSpacing(16)
        initials = "".join(p[0] for p in user.replace(".", " ").split()[:2]).upper() or "U"
        av = QLabel(initials)
        av.setObjectName("avatar")
        av.setFixedSize(32, 32)
        av.setAlignment(Qt.AlignCenter)
        av.setToolTip(user)
        tl.addWidget(av)
        cl.addWidget(top)

        # Sayfalar: açılışta yalnız ilk sayfa kurulur, diğerleri pencere göründükten hemen sonra sırayla
        # (build_rest) ya da ilk açıldıklarında kurulur. Açılışı hızlandırır; görünüm ve davranış aynıdır.
        self.stack = QStackedWidget()
        self.factories = {
            "dash": lambda: DashboardPage(self.store, self.go),
            "labels": lambda: LabelsPage(self.store),
            "check": lambda: CheckPage(self.store),
            "master": lambda: MasterPage(self.store),
            "hist": lambda: HistoryPage(self.store),
            "set": lambda: SettingsPage(self.store),
        }
        self.pages = {}
        self.page("labels")
        cl.addWidget(self.stack, 1)
        rl.addWidget(content, 1)
        self.setCentralWidget(root)
        set_toast(Toast(self))
        self.store.on(self.on_store)
        self.resize(1500, 920)
        self.go("labels")

    def page(self, key):
        p = self.pages.get(key)
        if p is None:
            p = self.pages[key] = self.factories[key]()
            self.stack.addWidget(p)
            if key == "check":
                p.checked.connect(lambda _: self.pages["dash"].render() if "dash" in self.pages else None)
        return p

    def build_rest(self):
        """Kalan sayfaları olay döngüsünü kilitlemeden birer birer kurar."""
        rest = [k for k, *_ in NAV if k not in self.pages]
        if rest:
            self.page(rest[0])
            QTimer.singleShot(0, self.build_rest)

    def go(self, key):
        self.navbtn[key].setChecked(True)
        page = self.page(key)
        self.stack.setCurrentWidget(page)
        meta = next(n for n in NAV if n[0] == key)
        self.crumb1.setText(meta[3])
        self.crumb2.setText(meta[1])
        if key == "dash":
            page.render()
        elif key == "hist":
            page.render()
        elif key == "set":
            page.render()
        elif key == "master":
            page.on_store_changed()
        elif key == "labels":
            page.sync_region()

    def on_store(self):
        if "master" in self.pages:
            self.pages["master"].on_store_changed()

    def global_search(self):
        q = self.search.text().strip()
        if q:
            self.go("hist")
            self.page("hist").set_query(q)

    def closeEvent(self, e):
        try:
            self.store.save_draft(self.pages["labels"].rows)
        except Exception:
            pass
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    try:  # Windows koyu temasından bağımsız, her zaman açık tema
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    app.setStyle("Fusion")
    pal = app.style().standardPalette()
    pal.setColor(QPalette.Window, QColor(C["bg"]))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.Text, QColor(C["text"]))
    pal.setColor(QPalette.Highlight, QColor("#dbe6fb"))
    pal.setColor(QPalette.HighlightedText, QColor(C["text"]))
    app.setPalette(pal)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE)
    ico = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))
    setup_fonts()
    w = MainWindow()
    w.show()
    QTimer.singleShot(0, w.build_rest)
    sys.exit(app.exec())
