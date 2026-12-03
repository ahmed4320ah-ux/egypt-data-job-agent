@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist ".env" (
    echo Copy .env.example to .env and configure Telegram first. See README.md.
    pause
    exit /b 1
)
where py >nul 2>nul
if errorlevel 1 (
    python agent.py telegram-test
    if errorlevel 1 goto fail
    python agent.py loop --notify
) else (
    py -3 agent.py telegram-test
    if errorlevel 1 goto fail
    py -3 agent.py loop --notify
)
:fail
pause
