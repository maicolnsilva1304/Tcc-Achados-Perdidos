@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 server.py create-staff) else (python server.py create-staff)
pause
