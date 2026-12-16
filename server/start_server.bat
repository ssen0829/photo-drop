@echo off
cd /d "%~dp0"
if not exist ".env" (
    echo [ERROR] Please copy .env.example to .env and set PHOTO_API_TOKEN first.
    pause
    exit /b 1
)
python server.py
pause
