@echo off
REM Double-clickable launcher for POLARIS on Windows.
REM Works regardless of the current working directory and bypasses ExecutionPolicy.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
if errorlevel 1 pause
