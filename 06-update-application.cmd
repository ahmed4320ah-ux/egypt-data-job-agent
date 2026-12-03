@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
py -3 -B radar_hourly.py --application-menu
pause
