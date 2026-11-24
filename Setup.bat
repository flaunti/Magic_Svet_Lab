@echo off
setlocal
cd /d "%~dp0"
py -3.13 --version >nul 2>&1 || (echo Install Python 3.13 and reopen this window. & pause & exit /b 1)
where ffmpeg >nul 2>&1 || (echo Install FFmpeg: winget install --id Gyan.FFmpeg -e & pause & exit /b 1)
where ffprobe >nul 2>&1 || (echo FFprobe is missing. Check FFmpeg installation. & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" py -3.13 -m venv .venv
if errorlevel 1 (pause & exit /b 1)
".venv\Scripts\python.exe" lab.py doctor
if errorlevel 1 (pause & exit /b 1)
echo Setup OK. Start.bat opens the local menu.
pause
