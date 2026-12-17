@echo off
REM Office PC: starts the platform server and the label watcher, each in its own window.
cd /d "%~dp0"
start "Faraz Jam platform" /min cmd /c start-server.bat
timeout /t 4 /nobreak >nul
start "FarazJam labels (office)" /min cmd /c printing\Office-watch.bat
echo Started: platform + label watcher. You can close this window.
timeout /t 5 >nul
