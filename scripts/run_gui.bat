@echo off
cd /d "%~dp0.."

where pythonw >nul 2>nul
if %ERRORLEVEL% equ 0 (
    start "" pythonw src\app_gui.py
) else if exist "C:\Python314\pythonw.exe" (
    start "" "C:\Python314\pythonw.exe" src\app_gui.py
) else (
    python src\app_gui.py
)
