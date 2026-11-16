@echo off
title Law Lens - Frontend
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "frontend\app.py" (
  echo [ERROR] Can't find frontend\app.py.
  echo Unzip the whole project first, then run this file from inside the project folder.
  goto fail
)

"%PY%" -c "import streamlit" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] The Python environment is missing or broken.
  echo Run run_backend.bat first. It repairs everything, then run this file again.
  goto fail
)

echo Starting Law Lens on http://127.0.0.1:8501  (keep this window open)
"%PY%" -m streamlit run frontend\app.py --server.address 127.0.0.1 --server.port 8501
echo.
echo [STOPPED] The frontend stopped. Read the error above.

:fail
echo.
pause
