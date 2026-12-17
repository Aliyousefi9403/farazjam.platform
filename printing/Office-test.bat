@echo off
REM Office PC: sends ONE test label to the Sony laptop through the shared folder
cd /d "%~dp0.."
.\python\python.exe printing\print_office.py test
pause
