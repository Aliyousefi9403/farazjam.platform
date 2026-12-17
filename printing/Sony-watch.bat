@echo off
REM Leave this window open on the Sony laptop: it prints every new label automatically
title FarazJam label printer
:loop
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Sony.ps1" -Mode watch
echo Restarting in 10 seconds...
timeout /t 10
goto loop
