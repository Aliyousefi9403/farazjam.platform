@echo off
REM Prints ONE test label on the TE200 (from this folder, no network needed)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Sony.ps1" -Mode test
pause
