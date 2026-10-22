# Keeps V-Mind alive. Restarts the server if /api/health stops responding.
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

$port = if ($env:V_MIND_PORT) { $env:V_MIND_PORT } else { "8001" }
$url = "http://127.0.0.1:$port"
$env:V_MIND_PORT = $port
$env:V_MIND_NO_BROWSER = "1"

Write-Host "V-Mind watchdog active on $url (Ctrl+C to stop)"

while ($true) {
    $alive = $false
    try {
        $resp = Invoke-WebRequest -Uri "$url/api/health" -TimeoutSec 5 -UseBasicParsing
        $alive = ($resp.StatusCode -eq 200)
    } catch {
        $alive = $false
    }

    if (-not $alive) {
        Write-Host "$(Get-Date -Format 'HH:mm:ss') server down - restarting..."
        Start-Process -FilePath "python" `
            -ArgumentList "run_server.py --no-open" `
            -WorkingDirectory $PSScriptRoot `
            -WindowStyle Hidden
        Start-Sleep -Seconds 10
    }

    Start-Sleep -Seconds 15
}
