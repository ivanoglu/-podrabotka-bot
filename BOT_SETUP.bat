@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
".venv\Scripts\python.exe" -X utf8 -B "demo-10011\launcher.py" setup
set "result=%errorlevel%"
if /i not "%~1"=="quiet" pause
exit /b %result%
