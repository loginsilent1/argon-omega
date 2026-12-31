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
echo Installing the AI engine (llama-cpp-python, in-process)...
%PY% -c "import llama_cpp" >nul 2>nul || %PY% -m pip install llama-cpp-python
if errorlevel 1 (
  echo note: engine install failed. Retry inside the app ^(Models -^> Install AI engine^),
  echo or put llama-server.exe in PATH or in .\bin\  ^(see README.md^).
) else (
  echo engine ready: the downloaded model will run in-process.
)
echo Until an engine is installed the chatbot runs in instant mode ^(greetings / math / facts^).
echo.
echo Start with:  start.bat
pause
