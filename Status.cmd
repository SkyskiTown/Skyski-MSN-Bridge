@echo off
setlocal
cd /d "%~dp0"
py -3 native_background.py status --config config.json %*
exit /b %errorlevel%
