#!/usr/bin/env bash
# Daily backup of the FMS database and uploaded files.
#   DB_NAME=farm_management BACKUP_DIR=/var/backups/fms RETENTION_DAYS=14 ./scripts/backup_db.sh
# Credentials: put them in a protected option file instead of the command line, e.g. ~/.fms-backup.cnf (chmod 600):
#   [client]
#   user=fms_backup
#   password=...
# and run with  MYSQL_OPTS="--defaults-extra-file=$HOME/.fms-backup.cnf".  The backup account needs SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT, PROCESS.
set -euo pipefail
DB_NAME="${DB_NAME:-farm_management}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
UPLOAD_DIR="${UPLOAD_DIR:-./uploads}"
STAMP="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
umask 077
DB_FILE="$BACKUP_DIR/${DB_NAME}_${STAMP}.sql.gz"
# --single-transaction: consistent snapshot without locking writers; routines/triggers are part of the schema
# shellcheck disable=SC2086
mysqldump ${MYSQL_OPTS:-} --single-transaction --routines --triggers --events --hex-blob --default-character-set=utf8mb4 "$DB_NAME" | gzip -9 > "$DB_FILE"
gzip -t "$DB_FILE"                                    # verify the archive is readable
echo "Database backup: $DB_FILE ($(du -h "$DB_FILE" | cut -f1))"
if [ -d "$UPLOAD_DIR" ] && [ -n "$(ls -A "$UPLOAD_DIR" 2>/dev/null | grep -v '^.gitkeep$' || true)" ]; then
  tar -czf "$BACKUP_DIR/uploads_${STAMP}.tar.gz" -C "$(dirname "$UPLOAD_DIR")" "$(basename "$UPLOAD_DIR")"
  echo "Uploads backup:  $BACKUP_DIR/uploads_${STAMP}.tar.gz"
fi
find "$BACKUP_DIR" -maxdepth 1 \( -name "${DB_NAME}_*.sql.gz" -o -name "uploads_*.tar.gz" \) -mtime +"$RETENTION_DAYS" -delete
echo "Old backups (older than $RETENTION_DAYS days) removed."
