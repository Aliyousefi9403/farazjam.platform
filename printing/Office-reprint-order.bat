@echo off
REM Office PC: reprint all labels of one order
cd /d "%~dp0.."
set /p N=Order number: 
.\python\python.exe printing\print_office.py order %N%
pause
