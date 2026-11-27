@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title KeevGO Distributed Compute System

:: Force High-DPI Per-Monitor V2 Crisp Scaling
set QT_AUTO_SCREEN_SCALE_FACTOR=1
set QT_ENABLE_HIGHDPI_SCALING=1
set QT_SCALE_FACTOR_ROUNDING_POLICY=PassThrough

echo ===================================================
echo     Launching KeevGO Distributed Compute Studio
echo ===================================================
echo.

set "PY_CMD=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_CMD=.venv\Scripts\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
) else if exist "%USERPROFILE%\anaconda3\python.exe" (
    set "PY_CMD=%USERPROFILE%\anaconda3\python.exe"
)

echo Starting KeevGO with !PY_CMD!...
"!PY_CMD!" gui_pyqt/app.py

if errorlevel 1 (
    echo.
    echo [ERROR] KeevGO exited with error code %errorlevel%.
    pause
)
