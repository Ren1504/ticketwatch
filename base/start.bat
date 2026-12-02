@echo off
title BMS Alert - Avengers Doomsday - Chennai 17 Dec
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

set "PY=python"
where py >nul 2>nul && set "PY=py -3"

if exist ".venv\.ready" goto run

echo [setup 1/3] Creating Python environment...
%PY% -m venv .venv
if errorlevel 1 goto nopython

echo [setup 2/3] Installing Playwright...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo [setup 3/3] Downloading browser - one time, about 150 MB...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto fail
echo ok> ".venv\.ready"
echo [setup] Done.
echo.

:run
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if /i "%~1"=="test" goto test
echo Watching BookMyShow. Keep this window open - close it to stop.
echo.
".venv\Scripts\python.exe" bms_alert.py
echo.
echo The watcher stopped.
pause
exit /b

:test
".venv\Scripts\python.exe" bms_alert.py --test-notify
echo.
echo Test sent. If the full-screen alarm appeared, double-click start.bat next.
pause
exit /b

:nopython
echo Could not create the Python environment.
echo Install Python 3.11 or newer from python.org and tick "Add to PATH".
pause
exit /b 1

:fail
echo Setup failed - see the messages above.
pause
exit /b 1
