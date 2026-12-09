#!/bin/sh
# Update the NAS to the latest code and restart. Run from this folder:
#   ./deploy.sh
# Data (./data, ./models) and certificates are untouched.
set -e
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "No .env here yet: copy .env.example to .env and fill in the keys first."
  exit 1
fi

for key in COMPOSE_PROFILES LAN_IP DEEPL_API_KEY EXAMPLE_CONTEXTS; do
  grep -q "^\(export \)\?$key=" .env || echo "Note: $key is missing from .env -- see .env.example."
done

for f in data/glossary.json data/glossary.public.json; do
  [ -f "$f" ] || echo "Note: $f not found -- copy it from your PC (see DEPLOY.md)."
done

git pull --ff-only
docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null

echo
docker compose ps
echo
echo "Done. Logs: docker compose logs -f kd-translate"
