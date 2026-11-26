@echo off
REM ---------------------------------------------------------------
REM  sketch2cad launcher - double-click to start the web app.
REM  First start: sets up a private Python environment (.venv) and
REM  installs the packages, which takes a few minutes. Later starts
REM  open the app in your browser within seconds.
REM  Close this window (or press Ctrl+C) to stop the app.
REM ---------------------------------------------------------------

REM Work from the folder this file is in, wherever it is started from.
cd /d "%~dp0"

if exist ".venv\Scripts\streamlit.exe" goto run

echo [sketch2cad] First start: setting up the Python environment.
echo.

REM Find Python 3.12: the "py" launcher first, then "python" on the PATH.
set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [sketch2cad] Python 3.12 was not found.
    echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^)
    echo or run:   winget install Python.Python.3.12
    echo Then double-click start.bat again.
    pause
    exit /b 1
)

echo [sketch2cad] Creating .venv with %PY% ...
%PY% -m venv .venv || goto setup_failed

echo [sketch2cad] Installing packages. This takes a few minutes the first time ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet || goto setup_failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto setup_failed
echo.
echo [sketch2cad] Setup complete.
echo.

:run
echo [sketch2cad] Starting... your browser will open in a moment.
echo [sketch2cad] Keep this window open while you use the app. Close it to stop.
echo.

REM headless=false lets Streamlit open the browser on the right address,
REM even if port 8501 is busy and it picks the next free port.
".venv\Scripts\streamlit.exe" run app.py --server.headless false

REM Only reached if the server stops or fails - keep the error visible.
pause
exit /b 0

:setup_failed
echo.
echo [sketch2cad] Setup failed - see the messages above.
echo Delete the ".venv" folder and double-click start.bat again to retry.
pause
exit /b 1
