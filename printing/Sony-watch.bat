@echo off
REM Leave this window open on the Sony laptop: it prints every new label automatically.
REM At each start it takes the newest printer script from the office (no manual copying).
title FarazJam label printer
:loop
copy /Y "\\192.168.1.150\Salon\FJ-printing\Sony.ps1" "%~dp0Sony.ps1" >nul 2>nul
copy /Y "\\192.168.1.150\Salon\FJ-printing\Sony-calibrate.bat" "%~dp0Sony-calibrate.bat" >nul 2>nul
copy /Y "\\192.168.1.150\Salon\FJ-printing\Sony-test.bat" "%~dp0Sony-test.bat" >nul 2>nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Sony.ps1" -Mode watch
echo Restarting in 10 seconds...
timeout /t 10
goto loop
