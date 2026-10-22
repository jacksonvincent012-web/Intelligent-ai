$env:V_MIND_PORT = "8001"
Set-Location $PSScriptRoot
python run_server.py
Read-Host "Press Enter to exit"
