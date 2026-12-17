@echo off
REM Office PC: update the platform to the newest version and send the printer files to the Sony.
REM With fj-token.txt (GitHub read-only token) it downloads by itself. Otherwise it uses the
REM newest farazjam.platform-main*.zip in Downloads. Your data folder and config.json are kept.
if /i not "%~dp0"=="%TEMP%\" (
  copy /Y "%~f0" "%TEMP%\fj-update.bat" >nul
  "%TEMP%\fj-update.bat"
  exit /b
)
set "APP=C:\farazjam.platform-main"
set "TOK="
if exist "%APP%\fj-token.txt" set /p TOK=<"%APP%\fj-token.txt"
if defined TOK (
  echo Downloading the newest version from GitHub...
  curl -sSL -f -H "Authorization: Bearer %TOK%" -o "%TEMP%\fj-latest.zip" https://api.github.com/repos/Aliyousefi9403/farazjam.platform/zipball/main
  if not errorlevel 1 goto unpack_api
  echo Download failed - trying the ZIP in Downloads instead.
)
set "Z="
for /f "delims=" %%f in ('dir /b /o-d "%USERPROFILE%\Downloads\farazjam.platform-main*.zip" 2^>nul') do if not defined Z set "Z=%%f"
if not defined Z (
  echo No ZIP found. Download it from GitHub ^(Code - Download ZIP^) and run this again.
  pause
  exit /b 1
)
echo Installing "%Z%" ...
tar -xf "%USERPROFILE%\Downloads\%Z%" -C C:\
if errorlevel 1 goto failed
goto sendprinter

:unpack_api
if exist "%TEMP%\fjx" rmdir /s /q "%TEMP%\fjx"
mkdir "%TEMP%\fjx"
tar -xf "%TEMP%\fj-latest.zip" -C "%TEMP%\fjx"
if errorlevel 1 goto failed
set "SRC="
for /d %%d in ("%TEMP%\fjx\*") do set "SRC=%%d"
robocopy "%SRC%" "%APP%" /E /NFL /NDL /NJH /NJS /NP /XD data data-demo .git /XF config.json fj-token.txt >nul
if errorlevel 8 goto failed

:sendprinter
xcopy "%APP%\printing" "\\192.168.1.150\Salon\FJ-printing\" /E /I /Y >nul
echo.
echo Updated. Printer files sent to the network folder (the Sony takes them when Sony-watch starts).
echo If the platform itself changed, close the server window and run start-all.bat.
pause
exit /b 0

:failed
echo Update failed. Nothing was deleted.
pause
exit /b 1
