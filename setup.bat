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
set ENGINE_OK=0
if exist "bin\windows\llama-server.exe" set ENGINE_OK=1
%PY% -c "import llama_cpp" >nul 2>nul && set ENGINE_OK=1
if "%ENGINE_OK%"=="0" (
  echo Installing the AI engine (llama-cpp-python, in-process)...
  %PY% -m pip install llama-cpp-python
  if not errorlevel 1 set ENGINE_OK=1
)
if "%ENGINE_OK%"=="1" (
  echo engine ready: bundled llama-server or llama-cpp-python will run the model.
) else (
  echo note: engine install failed. Retry inside the app ^(Models -^> Install AI engine^),
  echo or put llama-server.exe in PATH or in .\bin\windows\ ^(see README.md^).
)
echo Until an engine is installed the chatbot runs in instant mode ^(greetings / math / facts^).
echo.
echo Start with:  start.bat
pause
