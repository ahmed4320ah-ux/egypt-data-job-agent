@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist post-alerts mkdir post-alerts
if not exist post-alerts\*.eml (
    echo Place Google Alerts .eml messages in the post-alerts folder, then run again.
    start "" explorer.exe "%~dp0post-alerts"
    pause
    exit /b 0
)
where py >nul 2>nul
if errorlevel 1 (
    python agent.py scan --only-post-alerts --post-eml-dir post-alerts --dry-run
) else (
    py -3 agent.py scan --only-post-alerts --post-eml-dir post-alerts --dry-run
)
pause
