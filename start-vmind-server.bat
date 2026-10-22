@echo off
cd /d "%~dp0"
set V_MIND_PORT=8001
echo Starting V-Mind at http://127.0.0.1:8001 ...
start "" http://127.0.0.1:8001
python run_server.py --no-open
pause
