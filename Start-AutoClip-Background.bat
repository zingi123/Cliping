@echo off
title AutoClipping Studio - Background Auto-Render Worker
cd /d "%~dp0"
if not exist "data" mkdir "data"

if exist ".venv\Scripts\pythonw.exe" (
    start "AutoClippingBackground" /min ".venv\Scripts\pythonw.exe" app.py > "data\background_worker.log" 2>&1
    echo [OK] AutoClipping Background Worker started silently via .venv\Scripts\pythonw.exe!
) else if exist "venv\Scripts\pythonw.exe" (
    start "AutoClippingBackground" /min "venv\Scripts\pythonw.exe" app.py > "data\background_worker.log" 2>&1
    echo [OK] AutoClipping Background Worker started silently via venv\Scripts\pythonw.exe!
) else (
    start "AutoClippingBackground" /min pythonw app.py > "data\background_worker.log" 2>&1
    echo [OK] AutoClipping Background Worker started silently via system pythonw!
)

schtasks /create /tn "AutoClippingBackgroundWorker" /tr "\"%~dp0Start-AutoClip-Background.bat\"" /sc onlogon /rl limited /f >nul 2>&1
echo [OK] Registered Windows Logon auto-resume task (AutoClippingBackgroundWorker).
echo You can safely close Chrome or VS Code — rendering will continue in the background while your PC is on.
echo Studio URL: http://127.0.0.1:8770/studio
timeout /t 4 >nul
