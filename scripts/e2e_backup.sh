#!/usr/bin/env bash
# Encrypted backups for the all-in-one E2E server (the server is deleted twice a day).
#   bash scripts/e2e_backup.sh              database now -> /root/backups (+ Object Storage)
#   bash scripts/e2e_backup.sh files        recordings and files now (nightly; and on -Pull)
#   bash scripts/e2e_backup.sh fetch DIR    download the latest backups from Object Storage
#
# Every backup is encrypted (HIPAA): gpg, AES-256, with BACKUP_PASSPHRASE from the app's .env.
# Files on the server are only ever written encrypted. Recordings inside are encrypted a second
# time with DATA_ENCRYPTION_KEY (app/core/crypto.py): keep BOTH keys, apart from the backups.
#   restore:  gpg -d --batch --passphrase-file PASSFILE db-latest.sql.gz.gpg | gunzip | psql ...
#
# Object Storage settings: /root/kodera-secrets/backup.env with
#   S3_ENDPOINT (e.g. https://objectstore.e2enetworks.net), S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY
set -euo pipefail

APP=/root/kodera
SECRETS=/root/kodera-secrets
CONF=$SECRETS/backup.env
PASS=$SECRETS/backup.pass
DIR=/root/backups
KEEP=48   # local database copies (one day at 30 minutes)
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.e2e.yml)

have_s3() { [ -f "$CONF" ]; }
mc_setup() {
  # shellcheck disable=SC1090
  . "$CONF"
  if ! command -v mc >/dev/null; then
    curl -fsSL --retry 5 -o /usr/local/bin/mc https://dl.min.io/client/mc/release/linux-amd64/mc
    chmod +x /usr/local/bin/mc
  fi
  mc alias set eos "$S3_ENDPOINT" "$S3_ACCESS_KEY" "$S3_SECRET_KEY" >/dev/null
}

if [ "${1:-}" = fetch ]; then
  have_s3 || exit 1
  mc_setup
  mkdir -p "$2"
  mc cp -q "eos/$S3_BUCKET/kodera/db-latest.sql.gz.gpg" "$2/" >/dev/null
  mc cp -q "eos/$S3_BUCKET/kodera/files-latest.tar.gpg" "$2/" >/dev/null 2>&1 || true
  echo "fetched the latest backups from Object Storage"
  exit 0
fi

cd "$APP"
envval() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
secret=$(envval BACKUP_PASSPHRASE || true)
if [ -z "$secret" ]; then
  echo "ERROR: BACKUP_PASSPHRASE is not set in $APP/.env: no backup written (never unencrypted)" >&2
  exit 1
fi
umask 077
printf '%s' "$secret" > "$PASS"
encrypt() {  # stdin -> encrypted file $1
  gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-file "$PASS" \
    --symmetric --cipher-algo AES256 --compress-algo none -o "$1"
}
mkdir -p "$DIR"
stamp=$(date -u +%Y-%m-%d-%H%M)

if [ "${1:-}" = files ]; then
  file="$DIR/files-$stamp.tar.gpg"
  "${COMPOSE[@]}" exec -T app tar -c -C /app/data/storage . | encrypt "$file.part"
  mv "$file.part" "$file"
  mv -f "$file" "$DIR/files-latest.tar.gpg"
  if have_s3; then
    mc_setup
    mc cp -q "$DIR/files-latest.tar.gpg" "eos/$S3_BUCKET/kodera/files-latest.tar.gpg" >/dev/null
  fi
  echo "$stamp files backup saved ($(du -h "$DIR/files-latest.tar.gpg" | cut -f1), encrypted)"
  exit 0
fi

file="$DIR/db-$stamp.sql.gz.gpg"
"${COMPOSE[@]}" exec -T postgres \
  pg_dump --no-owner --no-privileges -U "$(envval POSTGRES_USER)" "$(envval POSTGRES_DB)" \
  | gzip | encrypt "$file.part"
# The backup must open again: decrypt and look at the start of the dump.
[ "$(gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASS" -d "$file.part" \
  | gunzip -c | head -c 100 | wc -c)" -gt 0 ] || { rm -f "$file.part"; echo "empty dump" >&2; exit 1; }
mv "$file.part" "$file"
cp "$file" "$DIR/db-latest.sql.gz.gpg"
ls -1t "$DIR"/db-2*.sql.gz.gpg | tail -n +$((KEEP + 1)) | xargs -r rm -f
rm -f "$DIR"/db-*.sql.gz "$DIR"/storage-*.tar.gz  # unencrypted copies of older versions

if have_s3; then
  mc_setup
  mc cp -q "$file" "eos/$S3_BUCKET/kodera/db-latest.sql.gz.gpg" >/dev/null
  mc cp -q "$file" "eos/$S3_BUCKET/kodera/daily/db-$(date -u +%F).sql.gz.gpg" >/dev/null
  echo "$stamp backup saved here and in Object Storage ($(du -h "$file" | cut -f1), encrypted)"
else
  echo "$stamp backup saved here only ($(du -h "$file" | cut -f1), encrypted); set up backup.env for Object Storage"
fi
