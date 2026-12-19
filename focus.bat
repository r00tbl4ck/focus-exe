@echo off
rem Launch Focus.exe on Windows from this checkout.
setlocal
set "DIR=%~dp0"
if not exist "%DIR%.venv\Scripts\pythonw.exe" (
    echo Creating virtual environment...
    py -3 -m venv "%DIR%.venv" || python -m venv "%DIR%.venv" || goto :error
    "%DIR%.venv\Scripts\python.exe" -m pip install --upgrade pip
    "%DIR%.venv\Scripts\python.exe" -m pip install -r "%DIR%requirements.txt" || goto :error
)
start "" "%DIR%.venv\Scripts\pythonw.exe" "%DIR%focus.py" %*
exit /b 0
:error
echo Installation failed. Make sure Python 3.12+ is installed from python.org.
pause
exit /b 1
