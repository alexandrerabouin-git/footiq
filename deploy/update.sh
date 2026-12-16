#!/bin/sh
# Mise à jour du site sur le serveur : récupère le code, reconstruit, relance.
# Les données (PostgreSQL) et les certificats HTTPS sont conservés.
set -eu
cd "$(dirname "$0")/.."
git pull --ff-only
docker compose --env-file backend/.env -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker image prune -f
echo "Site à jour."
