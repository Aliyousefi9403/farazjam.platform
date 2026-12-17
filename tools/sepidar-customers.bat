@echo off
REM READ-ONLY: exports the customer list from Sepidar to CSV. Changes nothing.
REM Run this ON THE SEPIDAR SERVER (right-click - Run as administrator).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sepidar-customers.ps1"
echo.
echo Copy the file sepidar-customers-Sepidar01.csv (or 02) to the office PC.
pause
