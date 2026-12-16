#!/bin/sh
# Restaure une sauvegarde (fichier .dump créé par pg_dump -Fc) dans la base du serveur.
# Usage : deploy/restore.sh footiq.dump
set -eu
cd "$(dirname "$0")/.."
[ -f "${1:-}" ] || { echo "Usage : deploy/restore.sh fichier.dump"; exit 1; }
docker compose --env-file backend/.env up -d db
docker compose --env-file backend/.env exec -T db \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$1"
echo "Base restaurée depuis $1. Relance le backend : docker compose ... restart backend"
