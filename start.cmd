@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.cmd first.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8003/advanced
.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8003
pause
