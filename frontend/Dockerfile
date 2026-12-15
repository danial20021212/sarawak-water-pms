# The web server image: builds the React app, then serves it with Caddy (Caddyfile: deploy/Caddyfile).
# Built by deploy/docker-compose.yml.
FROM node:24-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# The app calls both APIs on its own address; Caddy forwards these prefixes (see deploy/Caddyfile).
ENV VITE_API_URL=/schedule-api \
    VITE_GATEWAY_URL=/ai-api
RUN npm run build

FROM caddy:2
COPY --from=build /src/dist /srv
