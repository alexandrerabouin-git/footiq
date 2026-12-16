#!/bin/sh
# Sauvegarde quotidienne de PostgreSQL : un fichier compressé par jour, 14 jours gardés.
# À lancer par cron, ex. chaque nuit à 3 h :
#   0 3 * * * /home/ubuntu/AR_DataBall/deploy/backup.sh >> /home/ubuntu/backups/backup.log 2>&1
set -eu
cd "$(dirname "$0")/.."
DEST="${BACKUP_DIR:-$HOME/backups}"
mkdir -p "$DEST"
FILE="$DEST/footiq-$(date +%F).dump"
docker compose --env-file backend/.env exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$FILE.tmp"
mv "$FILE.tmp" "$FILE"
find "$DEST" -name 'footiq-*.dump' -mtime +14 -delete
echo "$(date '+%F %T') sauvegarde OK : $FILE ($(du -h "$FILE" | cut -f1))"
