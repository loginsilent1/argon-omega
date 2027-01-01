@echo off
cd /d "%~dp0backend"
where python >nul 2>nul && python server.py || py server.py
pause
