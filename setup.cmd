@echo off
setlocal
cd /d "%~dp0"
echo QuantForge Pro V3.1 - setup (Python 3.12)
if not exist server.py goto fail
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv
  if errorlevel 1 goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements-live.txt
if errorlevel 1 goto fail
if not exist .env copy .env.example .env >nul
echo Setup complete. Run start.cmd and open http://127.0.0.1:8003/advanced
pause
exit /b 0
:fail
echo Setup failed. Check Python 3.12, the folder and the error above.
pause
exit /b 1
