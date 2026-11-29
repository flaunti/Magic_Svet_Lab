@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
for /f "usebackq delims=" %%P in (`powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P;%PATH%"
set "PATH=%PATH%;%APPDATA%\npm;%LOCALAPPDATA%\Microsoft\WinGet\Links;%ProgramFiles%\nodejs"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (echo Run Setup.bat first. & pause & exit /b 1)
".venv\Scripts\python.exe" gateway.py configure
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
