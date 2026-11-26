# -*- mode: python ; coding: utf-8 -*-
# PyInstaller yapılandırması – tek dosyalık Windows exe (Python kurulu olmayan bilgisayarlar için)
# Derleme:  build_exe.bat   (veya: python -m PyInstaller gtl_label_manager.spec --noconfirm)

from PyInstaller.utils.hooks import collect_dynamic_libs

datas = [("fonts", "fonts"), ("assets", "assets")]
binaries = collect_dynamic_libs("zxingcpp") + collect_dynamic_libs("pymupdf")

# Kullanılmayan büyük Qt / bilimsel modüller paket dışı bırakılır (exe boyutu küçülür)
excludes = [
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "jupyter", "notebook", "pytest",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
    "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets", "PySide6.QtNetwork", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtXml", "PySide6.QtSvgWidgets", "PySide6.QtSpatialAudio",
]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=["zxingcpp", "pymupdf", "qrcode.util", "reportlab.graphics.barcode"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Ford_GTL_Label_Manager",
    icon="assets/app.ico",
    console=False,
    upx=False,
    runtime_tmpdir=None,
)
