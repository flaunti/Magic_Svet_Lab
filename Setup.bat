@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
call :refresh
where winget.exe >nul 2>&1 || (echo WinGet is missing. Install or update Microsoft App Installer first. & goto :fail)
echo [1/5] Python 3.13
py -3.13 --version >nul 2>&1
if not errorlevel 1 goto :python_ok
winget install --id Python.Python.3.13 -e --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :fail
call :refresh
:python_ok
py -3.13 --version || goto :fail
echo [2/5] FFmpeg and FFprobe
where ffmpeg.exe >nul 2>&1 && where ffprobe.exe >nul 2>&1 && goto :ffmpeg_ok
winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :fail
call :refresh
:ffmpeg_ok
where ffmpeg.exe >nul 2>&1 || goto :fail
where ffprobe.exe >nul 2>&1 || goto :fail
echo [3/5] Python environment
if not exist ".venv\Scripts\python.exe" py -3.13 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :fail
".venv\Scripts\python.exe" -c "import tkinter; print('Python and Tk OK')" || goto :fail
".venv\Scripts\python.exe" lab.py doctor || goto :fail
echo [4/5] Claude Code
where claude >nul 2>&1 && goto :claude_ok
echo Installing the official npm package. Node.js is required.
where npm.cmd >nul 2>&1 && goto :npm_ok
winget install --id OpenJS.NodeJS.LTS -e --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :agent_fail
call :refresh
:npm_ok
where npm.cmd >nul 2>&1 || goto :agent_fail
call npm.cmd install -g @anthropic-ai/claude-code@latest --registry=https://registry.npmjs.org
if errorlevel 1 goto :agent_fail
call :refresh
:claude_ok
echo [5/5] Checking Claude Code
call claude --version || goto :agent_fail
echo.
echo Setup OK. Run Configure.bat, then Test-Connection.bat, then Start.bat.
echo Studio.bat opens the offline editor without an account.
pause
exit /b 0
:agent_fail
echo Claude Code setup failed. The offline editor is ready; try Studio.bat.
echo Check npm and WinGet network access, reopen the terminal and rerun Setup.bat.
pause
exit /b 2
:fail
echo Setup incomplete. Check the error above, reopen this window and retry.
pause
exit /b 1
:refresh
for /f "usebackq delims=" %%P in (`powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P;%PATH%"
set "PATH=%PATH%;%APPDATA%\npm;%LOCALAPPDATA%\Microsoft\WinGet\Links;%LOCALAPPDATA%\Programs\Python\Launcher;%ProgramFiles%\nodejs"
exit /b 0
