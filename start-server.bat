@echo off
chcp 65001 >nul
title Faraz Jam platform
cd /d "%~dp0"
set PY=python\python.exe
if not exist "%PY%" set PY=python
:loop
echo Starting Faraz Jam platform...
"%PY%" run.py %*
if errorlevel 2 (
  echo.
  echo The port is busy - is the server already open in another window?
  pause
  exit /b 2
)
echo Server stopped. Restarting in 5 seconds (close this window to stop)...
timeout /t 5 /nobreak >nul
goto loop
