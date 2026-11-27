@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo   Launching KeevGO Web & Distributed Browser Studio
echo ========================================================
echo.

set "PY_CMD=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
) else if exist ".venv\Scripts\python.exe" (
    set "PY_CMD=.venv\Scripts\python.exe"
)

echo Starting Web Server at http://localhost:8080...
start "" "http://localhost:8080"
"!PY_CMD!" web_server.py

pause
