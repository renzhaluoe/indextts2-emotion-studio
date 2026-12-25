@echo off
setlocal
cd /d "%~dp0"
title IndexTTS-2 Emotion Studio - Setup

echo ============================================================
echo   IndexTTS-2 Emotion Studio - Windows Setup
echo ============================================================
echo.

where uv >nul 2>nul
if not errorlevel 1 goto :use_uv

set "PY_CMD="
py -3.11 --version >nul 2>nul && set "PY_CMD=py -3.11"
if not defined PY_CMD py -3.12 --version >nul 2>nul && set "PY_CMD=py -3.12"
if not defined PY_CMD python --version >nul 2>nul && set "PY_CMD=python"

if not defined PY_CMD (
    echo [ERROR] Python not found in PATH.
    echo Please install Python 3.10 - 3.12 from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [1/3] Creating virtual environment .venv using %PY_CMD% ...
%PY_CMD% -m venv .venv
if errorlevel 1 (
    echo [ERROR] Failed to create .venv.
    pause
    exit /b 1
)

echo [2/3] Upgrading pip and installing core desktop UI packages ...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install numpy send2trash
.venv\Scripts\python.exe -m pip install pywebview
if errorlevel 1 echo [INFO] pywebview skipped - Studio will open cleanly in your browser.

echo [3/3] Installing optional media and model download helpers ...
.venv\Scripts\python.exe -m pip install av
if errorlevel 1 echo [INFO] PyAV skipped - will use ComfyUI Python or ffmpeg for decoding.
.venv\Scripts\python.exe -m pip install modelscope huggingface-hub
if errorlevel 1 echo [INFO] Optional model download helpers skipped.

goto :done

:use_uv
echo [1/2] Found uv! Creating isolated Python 3.11 environment .venv ...
uv venv .venv --python 3.11
if errorlevel 1 uv venv .venv
echo [2/2] Installing desktop UI and helper packages ...
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

:done
echo.
echo ============================================================
echo   Setup finished! Double-click start.bat to launch Studio.
echo   Tip: In Studio, open Settings -^> Auto-Scan to link ComfyUI.
echo ============================================================
echo.
pause
