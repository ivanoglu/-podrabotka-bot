@echo off
cd /d "%~dp0"
chcp 65001 >nul
".venv\Scripts\python.exe" -B "demo-10011\launcher.py" start
if /i not "%~1"=="quiet" pause
