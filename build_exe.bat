@echo off
rem Ford GTL Label Manager - tasinabilir klasor paketini derler (dist\Ford_GTL_Label_Manager\ + zip)
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1"
pause
