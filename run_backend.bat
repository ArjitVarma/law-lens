@echo off
title Law Lens - Backend
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "backend\main.py" (
  echo [ERROR] Can't find backend\main.py.
  echo Unzip the whole project first, then run this file from inside the project folder.
  goto fail
)

if exist "%PY%" (
  "%PY%" -c "import fastapi, uvicorn, streamlit, chromadb" >nul 2>nul && goto run
  echo The Python environment is broken, probably because the folder was renamed or moved.
  echo Rebuilding it now...
  rmdir /s /q .venv
)

echo Setting up the Python environment. This takes a few minutes...
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if not exist "%PY%" (
  echo [ERROR] Could not create the .venv folder. Check that Python is installed: py --version
  goto fail
)
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Installing requirements failed. Read the messages above.
  goto fail
)

:run
"%PY%" -m backend.healthcheck
echo.
echo Starting backend on http://127.0.0.1:8000  (keep this window open)
"%PY%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
echo.
echo [STOPPED] The backend stopped. Read the error above.

:fail
echo.
pause
