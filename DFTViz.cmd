@echo off
setlocal
set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
    echo Create .venv and install requirements.txt first. See README.md.
    pause
    exit /b 1
)
start "" "%PYTHONW%" -B -X utf8 "%~dp0app.py" %*
