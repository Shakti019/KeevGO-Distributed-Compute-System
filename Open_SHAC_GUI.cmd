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
) else if exist "%USERPROFILE%\anaconda3\python.exe" (
    set "PY_CMD=%USERPROFILE%\anaconda3\python.exe"
) else if exist "%USERPROFILE%\miniconda3\python.exe" (
    set "PY_CMD=%USERPROFILE%\miniconda3\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
)

"!PY_CMD!" -c "import PyQt6.QtCore" >nul 2>&1
if errorlevel 1 (
    "!PY_CMD!" -c "import PyQt5.QtCore" >nul 2>&1
    if errorlevel 1 (
        echo [SETUP] PyQt6/PyQt5 not found in !PY_CMD!.
        if not exist ".venv\Scripts\python.exe" (
            echo [SETUP] Creating local virtual environment .venv...
            "!PY_CMD!" -m venv .venv
            if errorlevel 1 (
                echo [ERROR] Failed to create .venv. Make sure Python 3.10+ is installed.
                pause
                exit /b 1
            )
        )
        set "PY_CMD=.venv\Scripts\python.exe"
        echo [SETUP] Installing required GUI dependencies from requirements.txt...
        "!PY_CMD!" -m pip install --upgrade pip
        "!PY_CMD!" -m pip install -r requirements.txt
        if errorlevel 1 (
            echo [ERROR] Failed to install dependencies. Check your internet connection or Python setup.
            pause
            exit /b 1
        )
    )
)

echo Starting KeevGO with !PY_CMD!...
"!PY_CMD!" gui_pyqt/app.py

if errorlevel 1 (
    echo.
    echo [ERROR] KeevGO exited with error code %errorlevel%.
    pause
)
