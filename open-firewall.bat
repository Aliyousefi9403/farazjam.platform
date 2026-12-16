@echo off
REM Run once as Administrator (right click > Run as administrator):
REM lets phones on the factory WiFi reach port 8000 on this PC. Local network only.
netsh advfirewall firewall delete rule name="FarazJam platform 8000" >nul 2>&1
netsh advfirewall firewall add rule name="FarazJam platform 8000" dir=in action=allow protocol=TCP localport=8000 profile=any remoteip=localsubnet
pause
