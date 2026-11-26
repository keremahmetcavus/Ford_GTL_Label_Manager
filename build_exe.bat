@echo off
rem Ford GTL Label Manager - tek dosyalik exe derler (dist\Ford_GTL_Label_Manager.exe)
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller gtl_label_manager.spec --noconfirm --clean
echo.
echo Hazir: dist\Ford_GTL_Label_Manager.exe
pause
