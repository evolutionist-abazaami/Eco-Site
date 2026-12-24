FROM node:24-alpine AS build
WORKDIR /srv
COPY package*.json ./
RUN npm ci
COPY . .
ARG VITE_SATELLITE_TILES="" VITE_SATELLITE_ATTRIBUTION=""
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /srv/dist /srv
