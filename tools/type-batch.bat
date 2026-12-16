@echo off
REM Types a cutting batch into Opty-Way (open the cutting PC in AnyDesk first).
cd /d "%~dp0"
if not exist fjkey.txt (
  set /p FJKEY=Paste the key from Settings ^(fjk_...^): 
  call echo %%FJKEY%%> fjkey.txt
)
set /p FJKEY=<fjkey.txt
set /p BATCH=Cutting batch number: 
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0type-to-optyway.ps1" -Batch %BATCH% -Key %FJKEY%
pause
