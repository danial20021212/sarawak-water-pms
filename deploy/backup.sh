#!/usr/bin/env bash
# Back up the gateway database and the schedule storage. Run on the server, from anywhere:
#
#     bash ~/sarawak-water-pms/deploy/backup.sh            # into ~/backups
#     bash ~/sarawak-water-pms/deploy/backup.sh /some/dir  # into another folder
#
# Makes two files per run: gateway-<time>.sql.gz and storage-<time>.tar.gz. Backups older than
# 14 days in that folder are deleted; each deleted file is printed. Restore: DEPLOY.md, step 12.
set -euo pipefail
cd "$(dirname "$0")"
DEST="${1:-$HOME/backups}"
STAMP="$(date +%Y-%m-%d_%H%M)"
mkdir -p "$DEST"

# Each file is written as .part and renamed only when complete, so a failed run leaves no file
# that looks like a good backup (a leftover .part file can be deleted).
docker compose exec -T db pg_dump -U gateway -d gateway --clean --if-exists | gzip > "$DEST/gateway-$STAMP.sql.gz.part"
mv "$DEST/gateway-$STAMP.sql.gz.part" "$DEST/gateway-$STAMP.sql.gz"
docker compose exec -T p6-extract tar -czf - -C /data/storage . > "$DEST/storage-$STAMP.tar.gz.part"
mv "$DEST/storage-$STAMP.tar.gz.part" "$DEST/storage-$STAMP.tar.gz"
echo "Saved $DEST/gateway-$STAMP.sql.gz ($(du -h "$DEST/gateway-$STAMP.sql.gz" | cut -f1))"
echo "Saved $DEST/storage-$STAMP.tar.gz ($(du -h "$DEST/storage-$STAMP.tar.gz" | cut -f1))"

find "$DEST" -maxdepth 1 -type f \( -name 'gateway-*.sql.gz' -o -name 'storage-*.tar.gz' \) -mtime +14 \
    -print -delete | sed 's/^/Deleted old backup: /'
