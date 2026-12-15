@echo off
chcp 65001 >nul
title Faraz Jam platform - DEMO
cd /d "%~dp0"
set PY=python\python.exe
if not exist "%PY%" set PY=python
:loop
"%PY%" run.py --demo %*
if errorlevel 2 (
  echo The port is busy - is the server already open in another window?
  pause
  exit /b 2
)
echo Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop
