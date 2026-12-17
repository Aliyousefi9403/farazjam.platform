@echo off
REM Sony laptop: start the label printer automatically when Windows starts.
set "S=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FarazJam-printer.bat"
> "%S%" echo @echo off
>> "%S%" echo start "" "%~dp0Sony-watch.bat"
echo Done. The label printer now starts by itself after every restart.
pause
