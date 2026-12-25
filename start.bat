@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "studio.py"
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "studio.py"
    exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
    python "studio.py"
    pause
    exit /b 0
)

echo [ERROR] Python not found. Please run install.bat first.
pause
