@echo off
REM SOUNDARYA — Launch Local Device Agent + Web HUD on Windows 11
setlocal

if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

echo Starting SOUNDARYA Local Device Agent (127.0.0.1:8765)...
start "SOUNDARYA Device Agent" cmd /k python -m app.agent.agent_server

echo Starting SOUNDARYA Web HUD (http://127.0.0.1:8080)...
start "SOUNDARYA Web HUD" cmd /k python web_server.py 8080

timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8080"

echo SOUNDARYA is running. Close the terminal windows to stop.
