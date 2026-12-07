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

:: 1. Prefer isolated project .venv if already created
if exist ".venv\Scripts\python.exe" (
    set "PY_CMD=.venv\Scripts\python.exe"
    goto :check_deps
)

:: 2. Otherwise locate Python 3.10+ on this machine to bootstrap .venv
set "BASE_PY="
for %%P in (
    "%USERPROFILE%\anaconda3\python.exe"
    "%USERPROFILE%\miniconda3\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
) do (
    if not defined BASE_PY if exist %%P set "BASE_PY=%%~P"
)

if not defined BASE_PY (
    where py >nul 2>&1
    if not errorlevel 1 set "BASE_PY=py -3"
)
if not defined BASE_PY (
    set "BASE_PY=python"
)

echo [SETUP] Creating isolated .venv using !BASE_PY!...
!BASE_PY! -m venv .venv
if errorlevel 1 (
    echo [WARN] Could not create .venv; using !BASE_PY! directly.
    set "PY_CMD=!BASE_PY!"
) else (
    set "PY_CMD=.venv\Scripts\python.exe"
)

:check_deps
"!PY_CMD!" -c "import PyQt6.QtCore, PyQt6.QtWebEngineWidgets, psutil, PIL, requests, rich, websockets" >nul 2>&1
if errorlevel 1 (
    echo [SETUP] Installing KeevGO dependencies from requirements.txt...
    "!PY_CMD!" -m pip install --upgrade pip
    "!PY_CMD!" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies. Ensure Python 3.10+ and internet access are available.
        pause
        exit /b 1
    )
)

echo Starting KeevGO with !PY_CMD!...
"!PY_CMD!" gui_pyqt/app.py

if errorlevel 1 (
    echo.
    echo [ERROR] KeevGO exited with error code %errorlevel%.
    pause
)
