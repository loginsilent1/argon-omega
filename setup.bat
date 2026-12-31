@echo off
rem Argon Lite Chat - Windows PC setup. Downloads the phone-sized model by default.
rem For a bigger PC model:  setup.bat --ram-mb 4096
cd /d "%~dp0"
where python >nul 2>nul || (echo ERROR: python not found. Install Python 3.9+ from python.org and tick "Add to PATH" ^(or use the py launcher^). & pause & exit /b 1)
set PY=python
python --version >nul 2>nul || set PY=py
%PY% download_models.py --list
if "%~1"=="--ram-mb" (
  %PY% download_models.py --ram-mb %2
) else (
  %PY% download_models.py --phone
)
echo.
echo llama-server: put llama-server.exe in PATH or in .\bin\  (see README.md).
echo Until then the chatbot runs in instant mode (greetings / math / facts).
echo.
echo Start with:  start.bat
pause
