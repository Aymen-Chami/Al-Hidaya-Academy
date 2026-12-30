#!/usr/bin/env sh
# Runs inside the `backup` container (docker-compose.yml): one database dump a day into /backups.
#
# See what you have:   ls -lh backups
# Restore (replaces everything in the database):
#   docker compose -f docker-compose.yml stop api
#   gunzip -c backups/alhidaya-YYYYmmdd-HHMMSS.sql.gz \
#     | docker compose -f docker-compose.yml exec -T db psql -v ON_ERROR_STOP=1 -U alhidaya -d alhidaya
#   docker compose -f docker-compose.yml up -d
set -u
umask 077 # the dumps hold children's and payment records
DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
mkdir -p "$DIR"

backup() {
  name="$PGDATABASE-$(date -u +%Y%m%d-%H%M%S).sql"
  tmp="$DIR/.$name.partial"
  # Dump first and compress after, so a dump that fails halfway is noticed instead of kept.
  if pg_dump --clean --if-exists > "$tmp" && gzip -9 "$tmp" && mv "$tmp.gz" "$DIR/$name.gz"; then
    echo "$(date -u +%FT%TZ) wrote $name.gz ($(du -h "$DIR/$name.gz" | cut -f1))"
    find "$DIR" -name "$PGDATABASE-*.sql.gz" -mtime "+$KEEP_DAYS" -print -delete
  else
    echo "$(date -u +%FT%TZ) BACKUP FAILED; trying again in an hour" >&2
    rm -f "$tmp" "$tmp.gz"
  fi
}

while :; do
  # Older than 23 hours (or none yet) means it's time. Survives restarts without extra dumps.
  if [ -z "$(find "$DIR" -name "$PGDATABASE-*.sql.gz" -mmin -1380)" ]; then
    backup
  fi
  [ "${ONCE:-}" ] && exit 0
  sleep 3600
done
