@echo off
setlocal
cd /d "%~dp0"
if not exist "gold\schema.sql" goto extract
if not exist "run_local.py" goto extract
if not exist "web\index.html" goto extract
echo Starting Aurum locally. No pip install or virtual environment is required.
py -3 -S -c "import sys, sqlite3; sys.exit(sys.version_info[:2] < (3, 10))" >nul 2>&1
if not errorlevel 1 goto launcher
python -S -c "import sys, sqlite3; sys.exit(sys.version_info[:2] < (3, 10))" >nul 2>&1
if not errorlevel 1 goto direct
echo Python 3.10 or newer with SQLite is required. Python 3.12 is recommended.
goto failed
:launcher
py -3 -S -X utf8 run_local.py --open %*
goto done
:direct
python -S -X utf8 run_local.py --open %*
:done
if errorlevel 1 goto failed
exit /b 0
:extract
echo Extract the entire ZIP first, then open start_windows.cmd inside Aurum.
:failed
pause
exit /b 1
