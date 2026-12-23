@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Erreur : environnement Python absent. Lancez generate_v1.bat une premiere fois.
    exit /b 1
)
".venv\Scripts\python.exe" -m src.refresh_jira_token --config config.yaml
exit /b %ERRORLEVEL%
