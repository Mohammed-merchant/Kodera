# Place a test call with Twilio: Twilio rings the number, then connects it to the AI agent.
#   .\scripts\call_me_twilio.ps1 +919876543210
# Needs the server on Twilio (CALL_PROVIDER=twilio, TWILIO_STREAM_ENABLED=true).
# A trial account can only ring numbers verified in the Twilio console, and plays its
# trial message first (press any key, then the agent speaks).
param([Parameter(Mandatory = $true)][string]$To)

$envFile = Join-Path $PSScriptRoot "..\.env.e2e"
function Get-EnvValue($name) {
    ((Get-Content $envFile | Where-Object { $_ -match "^$name=" }) -replace "^$name=", "").Trim()
}
$sid = Get-EnvValue "TWILIO_ACCOUNT_SID"
$token = Get-EnvValue "TWILIO_AUTH_TOKEN"
$from = Get-EnvValue "TWILIO_PHONE_NUMBER"
$base = (Get-EnvValue "PUBLIC_BASE_URL").TrimEnd("/")
if (-not ($To -match '^\+\d{8,15}$')) { throw "Give the number with country code, e.g. +919876543210" }

$auth = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("${sid}:${token}"))
# Form body built by hand: StatusCallbackEvent must be sent once per value.
$pairs = @(
    "To=$([uri]::EscapeDataString($To))",
    "From=$([uri]::EscapeDataString($from))",
    "Url=$([uri]::EscapeDataString("$base/webhooks/twilio/voice"))",
    "StatusCallback=$([uri]::EscapeDataString("$base/webhooks/twilio/status"))",
    "StatusCallbackEvent=ringing",
    "StatusCallbackEvent=answered", "StatusCallbackEvent=completed"
)
$r = Invoke-RestMethod -Method Post -Headers @{ Authorization = "Basic $auth" } `
    -ContentType "application/x-www-form-urlencoded" -Body ($pairs -join "&") `
    -Uri "https://api.twilio.com/2010-04-01/Accounts/$sid/Calls.json"
"Calling $To from $from  (Sid: $($r.sid), status: $($r.status))"
