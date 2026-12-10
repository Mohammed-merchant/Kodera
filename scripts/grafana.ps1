# Open Grafana on the E2E server from this laptop (an SSH tunnel; Grafana is never public).
#   .\scripts\grafana.ps1 216.48.182.67
# Then log in at http://localhost:3000 as admin with GRAFANA_ADMIN_PASSWORD from .env.e2e.
# Keep this window open while you use Grafana; Ctrl+C closes the tunnel.
param([Parameter(Mandatory = $true, Position = 0)][string]$Ip, [int]$Port = 3000)
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$line = Get-Content (Join-Path $root ".env.e2e") | Where-Object { $_ -match '^GRAFANA_ADMIN_PASSWORD=' } | Select-Object -Last 1
if ($line) { Write-Host "Grafana login: admin / $($line.Split('=', 2)[1])" -ForegroundColor Cyan }
Write-Host "Opening http://localhost:$Port (Ctrl+C here to close)" -ForegroundColor Cyan
Start-Process "http://localhost:$Port"
ssh -N -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes -L "${Port}:127.0.0.1:3000" "root@$Ip"
