@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
where py >nul 2>nul
if errorlevel 1 (
    python agent.py scan --dry-run
) else (
    py -3 agent.py scan --dry-run
)
pause
