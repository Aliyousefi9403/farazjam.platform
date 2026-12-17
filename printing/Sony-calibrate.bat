@echo off
REM Teaches the TE200 where each label starts (feeds a few blank labels). Run once after loading a new roll or if the red light comes on.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Sony.ps1" -Mode calibrate
pause
