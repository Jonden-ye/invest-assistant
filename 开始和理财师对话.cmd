@echo off
cd /d "%~dp0" || exit /b 1
python -B -X utf8 -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 goto usepy
python -B -X utf8 start.py
if errorlevel 1 pause
exit /b
:usepy
py -3 -B -X utf8 start.py
if errorlevel 1 pause
