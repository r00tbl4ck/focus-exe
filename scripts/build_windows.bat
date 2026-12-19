@echo off
rem Build a standalone Windows bundle in dist\focus-exe\ with PyInstaller.
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto :error
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt || goto :error
".venv\Scripts\python.exe" scripts\make_ico.py || goto :error
".venv\Scripts\python.exe" -m pytest -q || goto :error
".venv\Scripts\pyinstaller.exe" --noconfirm --clean focus-exe.spec || goto :error
echo Built dist\focus-exe\focus-exe.exe
exit /b 0
:error
echo Build failed.
exit /b 1
