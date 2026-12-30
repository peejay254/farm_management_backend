#!/usr/bin/env bash
# Restore a backup into a database:   ./scripts/restore_db.sh backups/farm_management_20261220_013000.sql.gz [target_db]
# Restoring into the live database overwrites it: restore into a scratch database first to check the backup.
set -euo pipefail
FILE="${1:?usage: restore_db.sh <backup.sql.gz> [target_db]}"
TARGET="${2:-farm_management_restore}"
[ -r "$FILE" ] || { echo "Cannot read $FILE" >&2; exit 1; }
gzip -t "$FILE"
if [ "$TARGET" = "farm_management" ] && [ "${FORCE:-no}" != "yes" ]; then
  echo "Refusing to overwrite the live database. Re-run with FORCE=yes if you are sure." >&2; exit 2
fi
# shellcheck disable=SC2086
mysql ${MYSQL_OPTS:-} -e "CREATE DATABASE IF NOT EXISTS \`$TARGET\` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
# shellcheck disable=SC2086
gunzip -c "$FILE" | mysql ${MYSQL_OPTS:-} "$TARGET"
echo "Restored $FILE into database '$TARGET'. Verify with:  SELECT COUNT(*) FROM $TARGET.users;  SELECT * FROM $TARGET.v_inventory_reconciliation;"
