@echo off
rem Ford GTL Label Manager (Python) - gerekli paketler yoksa kurar ve uygulamayi acar
cd /d "%~dp0"
python -c "import PySide6, reportlab, qrcode, openpyxl, numpy, PIL, pymupdf, zxingcpp" 2>nul || python -m pip install -r requirements.txt
start "" pythonw main.py
