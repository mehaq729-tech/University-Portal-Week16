@echo off
cd /d "%~dp0"
set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if "%PY%"=="" python --version >nul 2>&1 && set PY=python
if "%PY%"=="" (
  echo Python is not installed. Install it from python.org ^(tick "Add Python to PATH"^).
  echo Meanwhile you can still open index.html directly: it works offline in the browser.
  pause
  exit /b
)
%PY% -m pip install flask
echo.
echo Portal starting at http://127.0.0.1:5000  - keep this window open.
%PY% app.py
echo.
echo Server stopped or failed. Read the message above.
pause
