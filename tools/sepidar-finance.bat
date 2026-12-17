@echo off
REM READ-ONLY: exports sales figures from Sepidar to \\192.168.1.150\Salon\FJ-Finance. Changes nothing.
REM Run this ON THE SEPIDAR SERVER. The platform picks the files up by itself within 10 minutes.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sepidar-finance.ps1"
echo.
pause
