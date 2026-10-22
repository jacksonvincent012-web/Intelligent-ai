@echo off
setlocal
title V-Mind AI Server
cd /d "%~dp0"
set "V_MIND_PORT=8001"
set "V_MIND_NO_BROWSER=1"

:: Make sure the core deps exist before starting (first run on a fresh machine).
python -c "import fastapi, uvicorn, openai" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies, this may take a minute...
  python -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
)

:: Start the server in its own window so it keeps running independently.
start "V-Mind Server" /min python run_server.py --no-open

:: Wait for /api/health, then open a proper app window.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$u='http://127.0.0.1:%V_MIND_PORT%';" ^
  "for($i=0;$i -lt 120;$i++){try{$r=Invoke-WebRequest -Uri ($u+'/api/health') -UseBasicParsing -TimeoutSec 2;if($r.StatusCode -eq 200){break}}catch{};Start-Sleep -Milliseconds 500};" ^
  "Start-Process msedge -ArgumentList ('--app='+$u),'--window-size=1400,900' -ErrorAction SilentlyContinue;" ^
  "if(-not $?){Start-Process $u}"

exit /b 0

:fail
echo.
echo Could not install dependencies. Run "python -m pip install -r requirements.txt" manually.
pause
exit /b 1
