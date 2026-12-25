@echo off
REM SOUNDARYA — One-Click Windows 11 Setup Script
setlocal enabledelayedexpansion

echo ==========================================================
echo   SOUNDARYA — Personal AI Assistant (Windows 11 Setup)
echo ==========================================================

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ not found. Install from https://www.python.org/downloads/
    echo         Make sure to check "Add Python to PATH".
    pause
    exit /b 1
)

if not exist "venv" (
    echo [-] Creating virtual environment...
    python -m venv venv
)

echo [-] Activating virtual environment...
call venv\Scripts\activate.bat

echo [-] Upgrading pip...
python -m pip install --upgrade pip

echo [-] Installing SOUNDARYA desktop dependencies...
pip install -r requirements-desktop.txt

if not exist ".env" (
    echo [-] Creating .env from .env.example...
    copy .env.example .env >nul
)

echo [-] Initializing SQLite database...
python -c "from app.database.db_engine import db_engine; print('Database ready at:', db_engine.db_path)"

echo [-] Running unit tests...
python -m unittest discover -s tests -p "test_*.py"

echo ==========================================================
echo   Setup Complete!
echo   Double-click scripts\start_soundarya.bat to launch.
echo ==========================================================
pause
