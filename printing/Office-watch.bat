@echo off
REM Office PC (the one running the platform): sends a label for every new order to the label folder
title FarazJam labels (office)
cd /d "%~dp0.."
:loop
.\python\python.exe printing\print_office.py watch
echo Restarting in 10 seconds...
timeout /t 10
goto loop
