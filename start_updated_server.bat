@echo off
title V-Mind Server
cd /d "%~dp0"
set V_MIND_PORT=8001
echo Starting V-Mind at http://127.0.0.1:8001
echo.
echo A browser window will open automatically.
echo Close this window to stop the server.
start "" http://127.0.0.1:8001
python run_server.py --no-open
pause
