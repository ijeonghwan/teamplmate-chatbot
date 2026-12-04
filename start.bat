@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto :error
)
if not exist ".venv\.teammate-ready" (
  .venv\Scripts\python.exe -m pip install -r requirements-lock.txt
  if errorlevel 1 goto :error
  echo ready> ".venv\.teammate-ready"
)
if not exist "servers\.env" copy "servers\.env.example" "servers\.env" >nul
echo.
echo TeamMate is starting. Open http://127.0.0.1:8000
echo Keep this window open. Press Ctrl+C to stop.
.venv\Scripts\python.exe -m servers.main
if errorlevel 1 goto :error
exit /b 0
:error
echo.
echo Could not start. Check Python 3.12+, internet access, and the error above.
pause
exit /b 1
