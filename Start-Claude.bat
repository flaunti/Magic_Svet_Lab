@echo off
setlocal
cd /d "%~dp0"
where claude >nul 2>&1 || (echo Claude Code is not installed. & pause & exit /b 1)
claude
