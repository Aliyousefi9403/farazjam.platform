@echo off
REM Office PC: install the newest ZIP from Downloads and send the printer files to the Sony.
REM 1) Download ZIP from GitHub  2) double-click this file. Your data folder is kept.
if /i not "%~dp0"=="%TEMP%\" (
  copy /Y "%~f0" "%TEMP%\fj-update.bat" >nul
  "%TEMP%\fj-update.bat"
  exit /b
)
set "Z="
for /f "delims=" %%f in ('dir /b /o-d "%USERPROFILE%\Downloads\farazjam.platform-main*.zip" 2^>nul') do if not defined Z set "Z=%%f"
if not defined Z (
  echo No farazjam.platform-main zip found in Downloads. Download it from GitHub first.
  pause
  exit /b 1
)
echo Installing "%Z%" ...
tar -xf "%USERPROFILE%\Downloads\%Z%" -C C:\
if errorlevel 1 (
  echo Unpacking failed.
  pause
  exit /b 1
)
xcopy "C:\farazjam.platform-main\printing" "\\192.168.1.150\Salon\FJ-printing\" /E /I /Y >nul
echo.
echo Done. Installed %Z% and sent the printer files to the network folder.
echo The Sony picks them up the next time Sony-watch.bat starts.
pause
