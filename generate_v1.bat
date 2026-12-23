@echo off
setlocal
cd /d "%~dp0"
if not exist .venv py -m venv .venv
if errorlevel 1 exit /b %ERRORLEVEL%
if not exist config.yaml copy config.example.yaml config.yaml
if errorlevel 1 exit /b %ERRORLEVEL%
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b %ERRORLEVEL%
".venv\Scripts\python.exe" -m src.main --config config.yaml %*
exit /b %ERRORLEVEL%
