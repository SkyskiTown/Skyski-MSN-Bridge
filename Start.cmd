@echo off
setlocal
cd /d "%~dp0"
py -3 bridge_service.py --config config.json %*
exit /b %errorlevel%
