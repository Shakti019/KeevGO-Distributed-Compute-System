@echo off
setlocal
cd /d "%~dp0"

:: Force High-DPI Per-Monitor V2 Crisp Scaling
set QT_AUTO_SCREEN_SCALE_FACTOR=1
set QT_ENABLE_HIGHDPI_SCALING=1
set QT_SCALE_FACTOR_ROUNDING_POLICY=PassThrough

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" gui_pyqt/app.py
) else if exist "%USERPROFILE%\anaconda3\python.exe" (
    "%USERPROFILE%\anaconda3\python.exe" gui_pyqt/app.py
) else (
    python gui_pyqt/app.py
)
if errorlevel 1 pause
