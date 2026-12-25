@echo off
REM SOUNDARYA — Package Windows 11 Executable using PyInstaller
setlocal

if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

echo [-] Installing PyInstaller...
pip install pyinstaller

echo [-] Building SOUNDARYA.exe...
pyinstaller --noconfirm --onedir --name SOUNDARYA ^
    --add-data "config;config" ^
    --add-data "web;web" ^
    main.py

echo ==========================================================
echo   Build finished! Executable folder: dist\SOUNDARYA\
echo   Run dist\SOUNDARYA\SOUNDARYA.exe to launch.
echo ==========================================================
pause
