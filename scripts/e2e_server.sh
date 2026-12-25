#!/usr/bin/env bash
# Builds the WHOLE Kodera system on one fresh E2E GPU server (run as root, by scripts/e2e_up.ps1):
#   model server (Gemma 4 12B, Whisper, voices) on the host, port 8080
#   call app + worker + Postgres + Redis in Docker, app on 127.0.0.1:8000
#   dashboards (web) + Caddy (HTTP) on 127.0.0.1:8090: /admin, /app -> web; /api, /ws, webhooks -> app
#   ngrok: https://<NGROK_URL> -> 127.0.0.1:8090
#   database and recordings: restored from the last encrypted backup, then backed up (database
#   every 30 minutes, files nightly), always encrypted (scripts/e2e_backup.sh)
#
# Expects /root/kodera-secrets/ with: app.env, ngrok.env (NGROK_AUTHTOKEN, NGROK_URL),
# optional backup.env (E2E Object Storage), optional restore.sql.gz.gpg and restore-files.tar.gpg
# (encrypted with BACKUP_PASSPHRASE of app.env; an old unencrypted restore.sql.gz also works).
# Safe to run again: finished steps are skipped.
set -Eeuo pipefail
trap 'echo "FAILED near line $LINENO" >&2' ERR

SECRETS=/root/kodera-secrets
APP=/root/kodera
REPO_URL=${REPO_URL:-https://github.com/Mohammed-merchant/Kodera.git}
REPO_BRANCH=${REPO_BRANCH:-platform}
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.e2e.yml -f docker-compose.monitoring.yml)
GPU_PORT=8080
LOG=/root/e2e-logs
mkdir -p "$LOG" /root/backups

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
die() { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
envval() { grep -E "^$1=" "$2" | tail -1 | cut -d= -f2-; }

[ -f "$SECRETS/app.env" ] || die "missing $SECRETS/app.env"
[ -f "$SECRETS/ngrok.env" ] || die "missing $SECRETS/ngrok.env"
# shellcheck disable=SC1091
. "$SECRETS/ngrok.env"
[ -n "${NGROK_AUTHTOKEN:-}" ] && [ -n "${NGROK_URL:-}" ] || die "ngrok.env needs NGROK_AUTHTOKEN and NGROK_URL"

say "1/8  System packages and Docker (waits for first-boot updates)"
for _ in $(seq 1 120); do
  fuser /var/lib/dpkg/lock-frontend /var/lib/apt/lists/lock >/dev/null 2>&1 || break
  sleep 5
done
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl ca-certificates psmisc cron iptables gnupg >/dev/null
# Docker now, before the model server setup starts its own apt-get in the background.
if ! command -v docker >/dev/null; then curl -fsSL https://get.docker.com | sh >/dev/null; fi
systemctl enable --now docker >/dev/null 2>&1 || true

say "2/8  Code"
if [ -d "$APP/.git" ]; then git -C "$APP" pull --ff-only -q; else git clone -q --depth 1 -b "$REPO_BRANCH" "$REPO_URL" "$APP"; fi
install -m 600 "$SECRETS/app.env" "$APP/.env"
echo "commit $(git -C "$APP" rev-parse --short HEAD)"

say "3/8  Model server (in the background; log: $LOG/model_server.log)"
KEY=$(envval LLM_API_KEY "$APP/.env")
[ -n "$KEY" ] || die "LLM_API_KEY is empty in app.env"
if curl -fsS -m 5 "http://127.0.0.1:$GPU_PORT/health" 2>/dev/null | grep -q '"status":"ok"'; then
  echo "already running"; MS_PID=""
else
  # BIND_HOST 0.0.0.0 so the Docker containers can reach it; the firewall below keeps it private.
  # Calls the AI answers at once, from the GPU memory: 16 GB (T4) -> 2, 24 GB (L4) -> 4, 40 GB+ -> 6.
  VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
  PAR=2; [ "${VRAM:-0}" -ge 20000 ] && PAR=4; [ "${VRAM:-0}" -ge 40000 ] && PAR=6
  echo "GPU memory ${VRAM} MiB: $PAR calls at once"
  ( cd /root && MODEL_SERVER_API_KEY="$KEY" LLM_SIZE=gemma4-12b WHISPER_SIZE=turbo LLM_PARALLEL=$PAR \
      PORT=$GPU_PORT BIND_HOST=0.0.0.0 SKIP_NGROK=1 \
      bash "$APP/model_server/bootstrap_e2e.sh" setup ) > "$LOG/model_server.log" 2>&1 &
  MS_PID=$!
fi

say "4/8  Firewall: model ports only for this machine and its containers"
for port in 8001 8002 8003 $GPU_PORT; do
  iptables -C INPUT -p tcp --dport "$port" -j DROP 2>/dev/null && continue
  iptables -A INPUT -p tcp --dport "$port" -i lo -j ACCEPT
  iptables -A INPUT -p tcp --dport "$port" -s 172.16.0.0/12 -j ACCEPT
  iptables -A INPUT -p tcp --dport "$port" -j DROP
done

say "5/8  Call app (Docker)"
cd "$APP"
"${COMPOSE[@]}" build -q app web
"${COMPOSE[@]}" up -d postgres redis
for _ in $(seq 1 60); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$("${COMPOSE[@]}" ps -q postgres)")" = healthy ] && break
  sleep 2
done

say "6/8  Database"
PGU=$(envval POSTGRES_USER .env); PGD=$(envval POSTGRES_DB .env)
psql_q() { "${COMPOSE[@]}" exec -T postgres psql -qtA -U "$PGU" -d "$PGD" "$@"; }
# An encrypted backup (.gpg, BACKUP_PASSPHRASE) or an old unencrypted one, to stdout.
unpack() {
  case "$1" in
    *.gpg)
      local pass; pass=$(envval BACKUP_PASSPHRASE "$APP/.env")
      [ -n "$pass" ] || die "BACKUP_PASSPHRASE is missing from app.env: cannot open $1"
      printf '%s' "$pass" | gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 0 -d "$1" ;;
    *) cat "$1" ;;
  esac
}
tables=$(psql_q -c "select count(*) from information_schema.tables where table_schema='public'")
if [ "$tables" = 0 ]; then
  DUMP=""
  if [ -f "$SECRETS/backup.env" ] && bash "$APP/scripts/e2e_backup.sh" fetch /root/backups/fetched; then
    [ -s /root/backups/fetched/db-latest.sql.gz.gpg ] && DUMP=/root/backups/fetched/db-latest.sql.gz.gpg
    [ -s /root/backups/fetched/files-latest.tar.gpg ] && cp /root/backups/fetched/files-latest.tar.gpg "$SECRETS/restore-files.tar.gpg"
  fi
  if [ -z "$DUMP" ] && [ -s "$SECRETS/restore.sql.gz.gpg" ]; then DUMP="$SECRETS/restore.sql.gz.gpg"; fi
  if [ -z "$DUMP" ] && [ -s "$SECRETS/restore.sql.gz" ]; then DUMP="$SECRETS/restore.sql.gz"; fi
  if [ -n "$DUMP" ]; then
    echo "restoring $DUMP ($(du -h "$DUMP" | cut -f1))"
    unpack "$DUMP" | gunzip -c | psql_q -v ON_ERROR_STOP=1 >/dev/null
    echo "restored: $(psql_q -c 'select count(*) from appointments') appointments"
  else
    echo "no backup found: starting with an empty database"
  fi
else
  echo "database already has $tables tables: kept"
fi
"${COMPOSE[@]}" run --rm --no-deps app alembic -c app/db/alembic.ini upgrade head
# Row-level security needs the app to run as a non-superuser role (docs/platform.md).
# When DATABASE_URL names a role other than the owner, create or update it with that password.
DBURL=$(envval DATABASE_URL .env)
RW_USER=$(printf '%s' "$DBURL" | sed -E 's#^[^:]+://([^:@]+).*#\1#')
if [ "$RW_USER" != "$PGU" ]; then
  RW_PW=$(printf '%s' "$DBURL" | sed -E 's#^[^:]+://[^:]+:([^@]+)@.*#\1#')
  # No terminal here, so getpass reads the password from stdin (and warns about it: harmless).
  printf '%s\n' "$RW_PW" | "${COMPOSE[@]}" run --rm -T --no-deps app python -m app.cli create-app-role "$RW_USER"
fi
"${COMPOSE[@]}" up -d app worker web caddy
# Recordings and files from the last backup, when this server has none yet.
if [ -s "$SECRETS/restore-files.tar.gpg" ] && \
   [ -z "$("${COMPOSE[@]}" exec -T app sh -c 'ls -A /app/data/storage 2>/dev/null')" ]; then
  unpack "$SECRETS/restore-files.tar.gpg" | "${COMPOSE[@]}" exec -T app tar -x -C /app/data/storage
  echo "restored $("${COMPOSE[@]}" exec -T app sh -c 'find /app/data/storage -type f | wc -l') files"
fi

say "Monitoring: Grafana on 127.0.0.1:3000 (laptop: .\scripts\grafana.ps1 <ip>)"
mkdir -p monitoring/secrets
printf '%s' "$KEY" > monitoring/secrets/llm_key
chmod 644 monitoring/secrets/llm_key   # read by the Prometheus container (nobody user)
grep -q '^GRAFANA_ADMIN_PASSWORD=' .env || echo "GRAFANA_ADMIN_PASSWORD=$(openssl rand -hex 12)" >> .env
"${COMPOSE[@]}" up -d prometheus loki alloy node-exporter grafana

say "7/8  Encrypted backups: database every 30 minutes, recordings and files nightly"
cat > /etc/cron.d/kodera-backup <<EOF
*/30 * * * * root bash $APP/scripts/e2e_backup.sh >> $LOG/backup.log 2>&1
10 3 * * * root bash $APP/scripts/e2e_backup.sh files >> $LOG/backup.log 2>&1
EOF
chmod 644 /etc/cron.d/kodera-backup
systemctl enable --now cron >/dev/null 2>&1 || true

if [ -n "${MS_PID:-}" ]; then
  echo "waiting for the model server (first build downloads ~12 GB)..."
  wait "$MS_PID" || { tail -n 30 "$LOG/model_server.log" >&2; die "model server setup failed (log above)"; }
fi
tail -n 5 "$LOG/model_server.log"

say "8/8  ngrok: $NGROK_URL -> 127.0.0.1:8090 (Caddy)"
if ! have ngrok; then
  curl -fsSL --retry 5 https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz | tar -xz -C /usr/local/bin ngrok
fi
ngrok config add-authtoken "$NGROK_AUTHTOKEN" >/dev/null
cat > /etc/systemd/system/kodera-ngrok.service <<EOF
[Unit]
Description=ngrok tunnel for Kodera
After=network-online.target docker.service
[Service]
EnvironmentFile=/root/kodera-secrets/ngrok.env
ExecStart=/usr/local/bin/ngrok http 127.0.0.1:8090 --url $NGROK_URL --log stdout
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable kodera-ngrok >/dev/null 2>&1
systemctl restart kodera-ngrok

ok=""
for _ in $(seq 1 30); do
  if curl -fsS -m 8 -H 'ngrok-skip-browser-warning: 1' "$NGROK_URL/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
[ -n "$ok" ] || { journalctl -u kodera-ngrok -n 15 --no-pager >&2; die "the app is not answering at $NGROK_URL"; }

say "LIVE: $NGROK_URL"
"${COMPOSE[@]}" ps --format '  {{.Service}}: {{.Status}}'
echo "  model server: $(curl -fsS -m 5 http://127.0.0.1:$GPU_PORT/health | head -c 120)"
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader | sed 's/^/  GPU: /'
