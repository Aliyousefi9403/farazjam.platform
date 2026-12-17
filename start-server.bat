@echo off
chcp 65001 >nul
title Faraz Jam platform
cd /d "%~dp0"
set PY=python\python.exe
if not exist "%PY%" (
  echo.
  echo The python folder is missing next to this file: %~dp0
  echo Extract the WHOLE zip to C:\ first, then run C:\farazjam.platform-main\start-server.bat
  echo Do not run it from inside WinRAR.
  pause
  exit /b 1
)
echo.
echo Open this on phones and other PCs (same network):
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do for /f "tokens=*" %%b in ("%%a") do echo    http://%%b:8000
echo.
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
