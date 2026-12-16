@echo off
REM READ-ONLY structure report of Sepidar, run from another PC over the network. Changes nothing.
cd /d "%~dp0"
set /p SRV=Sepidar SQL server (e.g. 192.168.1.150 or 192.168.1.150\SEPIDAR): 
set /p USR=SQL login (Enter = Windows login): 
set PW=
if not "%USR%"=="" set /p PW=SQL password: 
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sepidar-discover.ps1" -Server "%SRV%" -User "%USR%" -Password "%PW%"
echo.
echo Send the file sepidar-structure.txt from this folder.
pause
