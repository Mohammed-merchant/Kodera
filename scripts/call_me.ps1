# Place a test call: Exotel rings the number, then connects it to the AI agent.
#   .\scripts\call_me.ps1                 # rings 07861834341
#   .\scripts\call_me.ps1 09876543210     # rings another number
param([string]$To = "07861834341")

$envFile = Join-Path $PSScriptRoot "..\.env.e2e"
function Get-EnvValue($name) {
    ((Get-Content $envFile | Where-Object { $_ -match "^$name=" }) -replace "^$name=", "").Trim()
}
$key = Get-EnvValue "EXOTEL_API_KEY"
$token = Get-EnvValue "EXOTEL_API_TOKEN"
$auth = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("${key}:${token}"))

$r = Invoke-RestMethod -Method Post -Headers @{ Authorization = "Basic $auth" } `
    -Uri "https://api.exotel.com/v1/Accounts/mammedia2/Calls/connect.json" -Body @{
        From     = $To
        CallerId = "09513886363"
        Url      = "http://my.exotel.com/mammedia2/exoml/start_voice/1415252"
        CallType = "trans"
    }
"Calling $To  (Sid: $($r.Call.Sid), status: $($r.Call.Status))"
