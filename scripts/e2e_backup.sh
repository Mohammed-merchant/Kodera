#!/usr/bin/env bash
# Database backup for the all-in-one E2E server (the server is deleted twice a day).
#   bash scripts/e2e_backup.sh              dump now -> /root/backups (+ Object Storage if set up)
#   bash scripts/e2e_backup.sh fetch FILE   download the latest backup from Object Storage
# Object Storage settings: /root/kodera-secrets/backup.env with
#   S3_ENDPOINT (e.g. https://objectstore.e2enetworks.net), S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY
set -euo pipefail

APP=/root/kodera
CONF=/root/kodera-secrets/backup.env
DIR=/root/backups
KEEP=48   # local copies (one day at 30 minutes)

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
  mc cp -q "eos/$S3_BUCKET/kodera/db-latest.sql.gz" "$2" >/dev/null
  echo "fetched the latest backup from Object Storage"
  exit 0
fi

cd "$APP"
envval() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
mkdir -p "$DIR"
stamp=$(date -u +%Y-%m-%d-%H%M)
file="$DIR/db-$stamp.sql.gz"
docker compose -f docker-compose.yml -f docker-compose.e2e.yml exec -T postgres \
  pg_dump --no-owner --no-privileges -U "$(envval POSTGRES_USER)" "$(envval POSTGRES_DB)" | gzip > "$file.part"
[ "$(gunzip -c "$file.part" | head -c 100 | wc -c)" -gt 0 ] || { rm -f "$file.part"; echo "empty dump" >&2; exit 1; }
mv "$file.part" "$file"
cp "$file" "$DIR/db-latest.sql.gz"
ls -1t "$DIR"/db-2*.sql.gz | tail -n +$((KEEP + 1)) | xargs -r rm -f

if have_s3; then
  mc_setup
  mc cp -q "$file" "eos/$S3_BUCKET/kodera/db-latest.sql.gz" >/dev/null
  mc cp -q "$file" "eos/$S3_BUCKET/kodera/daily/db-$(date -u +%F).sql.gz" >/dev/null
  echo "$stamp backup saved here and in Object Storage ($(du -h "$file" | cut -f1))"
else
  echo "$stamp backup saved here only ($(du -h "$file" | cut -f1)); set up backup.env for Object Storage"
fi
