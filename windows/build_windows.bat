@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ==================================================
echo   PocketMedia Studio - Windows 11 Standalone EXE
echo ==================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo Python 3.11+ is not installed or not in PATH. Install from https://www.python.org/
    pause
    exit /b 1
)

echo [1/4] Installing Python dependencies...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install Python packages.
    pause
    exit /b 1
)

echo [2/4] Ensuring bundled FFmpeg & yt-dlp binaries in windows\bin\...
if not exist "bin" mkdir "bin"
if not exist "bin\ffmpeg.exe" (
    echo Downloading official FFmpeg Windows build (ffmpeg, ffprobe, ffplay)...
    powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://github.com/yt-dlp/FFmpeg-Builds/releases/latest/download/ffmpeg-master-latest-win64-gpl.zip' -OutFile 'bin\ffmpeg.zip'; Expand-Archive -Path 'bin\ffmpeg.zip' -DestinationPath 'bin\_fftmp' -Force; Get-ChildItem -Path 'bin\_fftmp' -Recurse -Include ffmpeg.exe,ffprobe.exe,ffplay.exe | Copy-Item -Destination 'bin\' -Force; Remove-Item 'bin\ffmpeg.zip','bin\_fftmp' -Recurse -Force"
)
if not exist "bin\yt-dlp.exe" (
    echo Downloading standalone yt-dlp.exe...
    powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' -OutFile 'bin\yt-dlp.exe'"
)

echo [3/4] Syncing MP3-Name-Fixer...
if exist "..\MP3-Name-Fixer" (
    if not exist "MP3-Name-Fixer" mkdir "MP3-Name-Fixer"
    copy /Y "..\MP3-Name-Fixer\*.py" "MP3-Name-Fixer\" >nul
    copy /Y "..\MP3-Name-Fixer\README.md" "MP3-Name-Fixer\" >nul
)

echo [4/4] Building PocketMedia Studio.exe (self-contained)...
python -m PyInstaller --noconfirm --onefile --windowed ^
    --icon=app_icon.ico ^
    --add-data "app_icon.ico;." ^
    --add-data "logo.png;." ^
    --add-data "MP3-Name-Fixer;MP3-Name-Fixer" ^
    --add-binary "bin\ffmpeg.exe;bin" ^
    --add-binary "bin\ffprobe.exe;bin" ^
    --add-binary "bin\ffplay.exe;bin" ^
    --add-binary "bin\yt-dlp.exe;bin" ^
    --collect-all customtkinter ^
    --collect-all yt_dlp ^
    --name "PocketMedia Studio" ^
    pocket_media_studio.py

echo.
echo Build complete!
echo Standalone all-in-one EXE: dist\PocketMedia Studio.exe
echo (Includes FFmpeg, ffprobe, ffplay, yt-dlp, and MP3-Name-Fixer built-in!)
pause
