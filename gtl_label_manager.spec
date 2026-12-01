# -*- mode: python ; coding: utf-8 -*-
# PyInstaller yapılandırması – taşınabilir (portable) klasör paketi, Python kurulu olmayan bilgisayarlar için
# Derleme:  build.ps1 / build_exe.bat   (veri klasörünü koruyarak derler ve zip üretir)
# Çıktı:    dist\Ford_GTL_Label_Manager\Ford_GTL_Label_Manager.exe + _internal\  – klasör olduğu gibi kopyalanır,
#           kurulum ve yönetici yetkisi gerekmez. Veri exe'nin yanındaki data\ klasöründedir.

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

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
    hiddenimports=["zxingcpp", "pymupdf", "qrcode.util", "reportlab.graphics.barcode",
                   "numpy", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont", "openpyxl"]
                  # NumPy 2.x iç modülleri (PyInstaller 6.5 kancası bunları kendiliğinden toplamıyor)
                  + collect_submodules("numpy._core") + collect_submodules("numpy.linalg"),
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Ford_GTL_Label_Manager",
    icon="assets/app.ico",
    console=False,
    upx=False,
)

# Kullanılmayan Qt kütüphaneleri, eklentileri ve çevirileri paketten çıkarılır (boyut + açılış hızı)
DROP = ("Qt6WebEngine", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6Network", "Qt6Svg", "Qt6OpenGL", "Qt6VirtualKeyboard",
        "opengl32sw", "translations", "qdirect2d", "qminimal", "qoffscreen", "qwebgl")
a.binaries = [b for b in a.binaries if not any(k.lower() in b[0].lower() for k in DROP)]
a.datas = [d for d in a.datas if not any(k.lower() in d[0].lower() for k in DROP)]

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Ford_GTL_Label_Manager")
