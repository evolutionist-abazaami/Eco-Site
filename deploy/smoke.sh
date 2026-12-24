#!/bin/sh
# Checks a running compose stack: API, administrator command, access rules, rate limit and backup.
# Used by CI. It creates a test account, so do not run it on a live site.  Usage: sh deploy/smoke.sh [url]
set -eu
URL=${1:-http://localhost}
EMAIL="smoke-$(date +%s)@example.com"
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
check() { [ "$2" = "$3" ] && echo "ok    $1" || { echo "FAIL  $1: expected $2, got $3"; exit 1; }; }

check "API and database" 200 "$(code "$URL/api/health")"
check "API documentation" 200 "$(code "$URL/api/docs")"
check "API schema" 200 "$(code "$URL/api/openapi.json")"
check "app pages load directly" 200 "$(code "$URL/app/map")"
check "PostGIS in use" 1 "$(docker compose exec -T db psql -U postgres -d ecosite -Atc "SELECT count(*) FROM pg_extension WHERE extname = 'postgis'")"

TOKEN=$(curl -sf "$URL/api/auth/register" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"correct horse battery\",\"full_name\":\"Smoke Test\"}" | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
check "new accounts are not administrators" 403 "$(code "$URL/api/admin/users" -H "Authorization: Bearer $TOKEN")"
docker compose exec -T api python -m app.make_admin "$EMAIL"
check "administrator command" 200 "$(code "$URL/api/admin/users" -H "Authorization: Bearer $TOKEN")"

docker compose exec -T db pg_dump -U postgres -Fc ecosite > /tmp/ecosite.dump
docker compose exec -T db pg_restore --list < /tmp/ecosite.dump | grep -q 'TABLE DATA public analyses'
echo "ok    database backup"

LOGIN='{"email":"nobody@example.com","password":"wrong password"}'
for _ in $(seq 25); do LAST=$(code "$URL/api/auth/login" -H 'Content-Type: application/json' -H "X-Forwarded-For: 203.0.113.$_" -d "$LOGIN"); done
check "repeated sign-ins are limited, even with forged addresses" 429 "$LAST"
OTHER=$(docker compose exec -T worker python -c "
import urllib.request as u, urllib.error as e
try: u.urlopen(u.Request('http://web/api/auth/login', b'$LOGIN', {'Content-Type': 'application/json'}))
except e.HTTPError as x: print(x.code)")
check "other visitors can still sign in" 401 "$OTHER"
