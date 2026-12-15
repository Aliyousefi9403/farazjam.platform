@echo off
REM Run once as Administrator (right click > Run as administrator):
REM lets phones on the factory WiFi reach port 8000 on this PC. Local network only.
netsh advfirewall firewall add rule name="FarazJam platform 8000" dir=in action=allow protocol=TCP localport=8000 profile=private,domain
pause
