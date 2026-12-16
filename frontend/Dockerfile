# Site web de production : le front est compilé, puis servi par Caddy (HTTPS automatique,
# compression, cache) qui transmet aussi /api au backend.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
# npm ci respecte le lockfile ; s'il a été créé sur un autre système (Windows) et qu'un binaire
# natif manque pour ARM, on réinstalle sans lui.
RUN npm ci --no-audit --no-fund || (rm -rf node_modules package-lock.json && npm install --no-audit --no-fund)
COPY . .
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /app/dist /srv
