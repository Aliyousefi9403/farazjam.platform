@echo off
REM Faraz Jam: READ-ONLY report of the Sepidar database structure. Changes nothing.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sepidar-discover.ps1"
echo.
echo Send the file sepidar-structure.txt from this folder.
pause
