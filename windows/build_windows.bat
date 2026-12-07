@echo off
setlocal
cd /d "%~dp0"

echo Checking Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo Python 3 is not installed or not in PATH. Install Python 3.11+ from python.org.
    pause
    exit /b 1
)

echo Installing dependencies...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo Building PocketMedia Studio.exe...
python -m PyInstaller --noconfirm --onefile --windowed --icon=app_icon.ico --add-data "app_icon.ico;." --add-data "logo.png;." --name "PocketMedia Studio" pocket_media_studio.py

echo.
echo Build complete! Executable is at:
echo   dist\PocketMedia Studio.exe
echo.
echo Note: Ensure ffmpeg.exe and ffprobe.exe are in PATH or in the same folder as the .exe.
pause
