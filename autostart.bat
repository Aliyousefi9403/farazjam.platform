@echo off
REM Office PC: start the platform and the label watcher automatically when Windows starts.
set "S=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FarazJam-platform.bat"
> "%S%" echo @echo off
>> "%S%" echo start "" "%~dp0start-all.bat"
echo Done. The platform and the label watcher now start by themselves after every restart.
pause
