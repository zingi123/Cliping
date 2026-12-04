@echo off
title Stop AutoClipping Background Worker
taskkill /FI "WINDOWTITLE eq AutoClippingBackground*" /F >nul 2>&1
wmic process where "name='pythonw.exe' and commandline like '%%app.py%%'" call terminate >nul 2>&1
schtasks /delete /tn "AutoClippingBackgroundWorker" /f >nul 2>&1
echo [OK] AutoClipping Background Worker stopped and startup task removed.
timeout /t 3 >nul
