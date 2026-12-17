@echo off
REM Teaches the TE200 the real label length and gap (feeds a few blank labels).
REM Run once after loading a new roll or if the red light comes on.
copy /Y "\\192.168.1.150\Salon\FJ-printing\Sony.ps1" "%~dp0Sony.ps1" >nul 2>nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Sony.ps1" -Mode calibrate
pause
