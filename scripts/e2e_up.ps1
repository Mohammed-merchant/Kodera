# Build the WHOLE system on a fresh E2E GPU server from this laptop (one command, ~15-20 min):
#
#   .\scripts\e2e_up.ps1 164.52.192.143              # new server: restores the last backup
#   .\scripts\e2e_up.ps1 164.52.192.143 -FromVps     # first time: copy the database from AWS
#   .\scripts\e2e_up.ps1 164.52.192.143 -Pull        # only download the latest backups here
#
# Backups are always encrypted (BACKUP_PASSPHRASE in .env.e2e) and kept in C:\KoderaBackups,
# outside OneDrive (patient data must not sync to a personal cloud). -BackupDir changes it.
#
# Before it, once per new server, put this laptop's key on it (asks for the root password):
#   type C:\Users\moham\.ssh\id_ed25519.pub | ssh root@IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
#
# Reads (never committed): .env.e2e (call app), .env.e2e.ngrok (NGROK_AUTHTOKEN, NGROK_URL),
# optional .env.e2e.backup (E2E Object Storage: S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY).
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Ip,
    [switch]$FromVps,
    [switch]$Pull,
    [string]$VpsKey = "C:\Users\moham\Downloads\ssh.pem",
    [string]$Vps = "ubuntu@16.178.65.89",
    [string]$BackupDir = "C:\KoderaBackups"
)
$ErrorActionPreference = "Continue"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$target = "root@$Ip"
$opts = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=accept-new",
          "-o", "ServerAliveInterval=20")
$backups = $BackupDir
New-Item -ItemType Directory -Force $backups | Out-Null
$legacy = Join-Path $root "backups\e2e"   # unencrypted backups of older versions

function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }
function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

Step "Checking SSH access to $target"
ssh @opts $target "true" 2>$null
if ($LASTEXITCODE -ne 0) {
    ssh-keygen -R $Ip 2>$null | Out-Null   # a rebuilt server has a new host key
    ssh @opts $target "true" 2>$null
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "This laptop's key is not on the server yet. Run this once (it asks for the root password):"
    Write-Host "  type C:\Users\moham\.ssh\id_ed25519.pub | ssh root@$Ip `"mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys`""
    exit 1
}

if ($Pull) {
    Step "Making and downloading encrypted backups (database, recordings and files)"
    ssh @opts $target "bash /root/kodera/scripts/e2e_backup.sh && bash /root/kodera/scripts/e2e_backup.sh files"
    if ($LASTEXITCODE -ne 0) { Fail "the backup failed on the server" }
    foreach ($f in "db-latest.sql.gz.gpg", "files-latest.tar.gpg") {
        scp @opts "${target}:/root/backups/$f" (Join-Path $backups $f)
        if ($LASTEXITCODE -ne 0) { Fail "download of $f failed" }
    }
    Write-Host "Saved to $backups (encrypted: db-latest.sql.gz.gpg, files-latest.tar.gpg)"
    exit 0
}

foreach ($f in ".env.e2e", ".env.e2e.ngrok") {
    if (-not (Test-Path (Join-Path $root $f))) { Fail "$f is missing in $root" }
}
if (-not (Select-String -Path (Join-Path $root ".env.e2e") -Pattern '^BACKUP_PASSPHRASE=.{16,}' -Quiet)) {
    Fail "BACKUP_PASSPHRASE (16+ characters) is missing in .env.e2e: backups are always encrypted"
}

$dump = $null
if ($FromVps) {
    Step "Copying the database from the AWS server"
    $remote = "cd ~/kodera && U=`$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2-) && D=`$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2-) && docker compose exec -T postgres pg_dump --no-owner --no-privileges -U `$U `$D | gzip > /tmp/kodera-db.sql.gz && ls -la /tmp/kodera-db.sql.gz"
    ssh -i $VpsKey -o IdentitiesOnly=yes -o BatchMode=yes $Vps $remote
    if ($LASTEXITCODE -ne 0) { Fail "database dump on the AWS server failed" }
    $dump = Join-Path $backups "from-vps.sql.gz"
    scp -i $VpsKey -o IdentitiesOnly=yes -o BatchMode=yes "${Vps}:/tmp/kodera-db.sql.gz" $dump
    if ($LASTEXITCODE -ne 0) { Fail "could not download the database" }
} elseif (Test-Path (Join-Path $backups "db-latest.sql.gz.gpg")) {
    $dump = Join-Path $backups "db-latest.sql.gz.gpg"   # used only when Object Storage has none
} elseif (Test-Path (Join-Path $legacy "db-latest.sql.gz")) {
    $dump = Join-Path $legacy "db-latest.sql.gz"   # an unencrypted backup of an older version
}
$filesDump = Join-Path $backups "files-latest.tar.gpg"
if (-not (Test-Path $filesDump)) { $filesDump = $null }

Step "Uploading settings"
ssh @opts $target "mkdir -p /root/kodera-secrets && chmod 700 /root/kodera-secrets"
$files = @{ ".env.e2e" = "app.env"; ".env.e2e.ngrok" = "ngrok.env"; ".env.e2e.backup" = "backup.env" }
foreach ($k in $files.Keys) {
    $src = Join-Path $root $k
    if (Test-Path $src) {
        scp @opts $src "${target}:/root/kodera-secrets/$($files[$k])"
        if ($LASTEXITCODE -ne 0) { Fail "upload of $k failed" }
    }
}
if ($dump) {
    $name = if ($dump.EndsWith(".gpg")) { "restore.sql.gz.gpg" } else { "restore.sql.gz" }
    scp @opts $dump "${target}:/root/kodera-secrets/$name"
    if ($FromVps) { Remove-Item $dump -Force }   # an unencrypted copy: not kept on this laptop
}
if ($filesDump) { scp @opts $filesDump "${target}:/root/kodera-secrets/restore-files.tar.gpg" }
scp @opts (Join-Path $root "scripts\e2e_server.sh") "${target}:/root/e2e_server.sh"
ssh @opts $target "chmod 600 /root/kodera-secrets/*"

Step "Building the server (runs on the server; safe if this window closes)"
# A pid file, not pgrep -f: pgrep would also match this ssh command's own shell.
$running = 'p=$(cat /root/e2e-up.pid 2>/dev/null) && kill -0 $p 2>/dev/null'
ssh @opts $target "$running || (setsid nohup bash /root/e2e_server.sh > /root/e2e-up.log 2>&1 < /dev/null & echo `$! > /root/e2e-up.pid)"
$shown = 0
$start = Get-Date
while ($true) {
    Start-Sleep -Seconds 15
    $log = ssh @opts $target "cat /root/e2e-up.log 2>/dev/null" 2>$null
    if ($log) {
        $lines = @($log)
        if ($lines.Count -gt $shown) { $lines[$shown..($lines.Count - 1)] | ForEach-Object { Write-Host $_ }; $shown = $lines.Count }
        $text = $lines -join "`n"
        if ($text -match "==> LIVE:") { break }
        if ($text -match "FAILED near line|ERROR:") {
            $alive = ssh @opts $target "$running && echo yes" 2>$null
            if (-not $alive) { Fail "the build stopped (see above). Fix it and run this command again: it resumes." }
        }
    }
    if (((Get-Date) - $start).TotalMinutes -gt 50) { Fail "still not done after 50 minutes: ssh $target 'tail -50 /root/e2e-up.log'" }
}
$mins = [int]((Get-Date) - $start).TotalMinutes
Write-Host "`nDone in $mins min." -ForegroundColor Green
