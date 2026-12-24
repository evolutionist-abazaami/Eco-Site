#!/bin/sh
# Sets up Ecosite on a fresh Ubuntu or Debian server.  Usage: sudo sh setup-server.sh your-domain.org
# Safe to run again: it updates the code and keeps the existing settings and data.
set -eu
DOMAIN=${1:?Give your domain, for example: sudo sh setup-server.sh ecosite.example.org}
REPO=https://github.com/evolutionist-abazaami/Eco-Site.git

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh && sh /tmp/get-docker.sh
fi
if [ ! -f docker-compose.yml ]; then
  command -v git >/dev/null || { apt-get update && apt-get install -y git; }
  if [ -d /opt/ecosite ]; then git -C /opt/ecosite pull --ff-only; else git clone "$REPO" /opt/ecosite; fi
  cd /opt/ecosite
fi

if [ ! -f .env ]; then
  umask 077
  secret() { openssl rand -hex 32; }
  case "$DOMAIN" in :*) URL=http://localhost ;; *) URL="https://$DOMAIN" ;; esac
  sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(secret)|" -e "s|^ECOSITE_APP_PASSWORD=.*|ECOSITE_APP_PASSWORD=$(secret)|" \
      -e "s|^ECOSITE_SECRET_KEY=.*|ECOSITE_SECRET_KEY=$(secret)|" -e "s|^SITE_ADDRESS=.*|SITE_ADDRESS=$DOMAIN|" \
      -e "s|^PUBLIC_URL=.*|PUBLIC_URL=$URL|" -e "s|^HTTPS_PORT=.*|HTTPS_PORT=${HTTPS_PORT:-443}|" .env.example > .env
  echo "Created $(pwd)/.env with new random passwords. Keep a private copy of it."
fi

docker compose up --build --detach --wait --wait-timeout 300 web worker
echo "Ecosite is running at $(grep '^PUBLIC_URL=' .env | cut -d= -f2-)"
echo "Next: register in the app, then run:  cd $(pwd) && docker compose exec api python -m app.make_admin YOUR_EMAIL"
