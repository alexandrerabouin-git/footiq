#!/bin/sh
# Mise à jour du site sur le serveur : récupère le code, reconstruit, relance.
# Les données (PostgreSQL) et les certificats HTTPS sont conservés.
set -eu
cd "$(dirname "$0")/.."
git pull --ff-only
FILES="-f docker-compose.yml -f docker-compose.prod.yml"
# tunnel Cloudflare (docker-compose.tunnel.yml) si TUNNEL=1 dans backend/.env
grep -q '^TUNNEL=1' backend/.env && FILES="$FILES -f docker-compose.tunnel.yml"
docker compose --env-file backend/.env $FILES up -d --build
docker image prune -f
echo "Site à jour."
