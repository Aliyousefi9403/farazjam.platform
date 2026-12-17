@echo off
REM Runs the READ-ONLY Sepidar sales export every hour, so the managers' sales page stays current.
REM Run ONCE on the Sepidar server. Windows asks for this user's password (needed to run while logged off).
REM To stop it later:  schtasks /delete /tn FarazJam-SepidarFinance /f
cd /d "%~dp0"
schtasks /create /tn FarazJam-SepidarFinance /sc hourly /ru "%USERDOMAIN%\%USERNAME%" /tr "powershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0sepidar-finance.ps1\"" /f
echo.
schtasks /run /tn FarazJam-SepidarFinance
echo Started. In about a minute the files appear in \\192.168.1.150\Salon\FJ-Finance
pause
