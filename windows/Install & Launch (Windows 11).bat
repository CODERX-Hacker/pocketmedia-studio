@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   PocketMedia Studio - Windows 11 Setup
echo ============================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo Installing Python 3.12 via winget...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
)

where ffmpeg >nul 2>&1
if errorlevel 1 (
    if not exist "bin\ffmpeg.exe" (
        echo Installing FFmpeg via winget...
        winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    )
)

echo Installing Python packages (customtkinter, yt-dlp, pillow)...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install customtkinter yt-dlp pillow

echo Creating Desktop shortcut...
powershell -NoProfile -Command "$s=(New-Object -COM WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\PocketMedia Studio.lnk'); $s.TargetPath='%~dp0PocketMedia Studio.vbs'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0app_icon.ico'; $s.Save()"

echo.
echo Launching PocketMedia Studio...
wscript "%~dp0PocketMedia Studio.vbs"
