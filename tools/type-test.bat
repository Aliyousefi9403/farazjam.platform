@echo off
REM Types one TEST row (1250 Tab 800 Tab 1 Tab TEST-01 Enter) into the window you click within 8 seconds.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0type-to-optyway.ps1" -Test
pause
