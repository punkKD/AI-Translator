#!/bin/sh
# Put data/ back from one of the app's automatic backups. Run from this folder:
#
#   ./restore.sh                     list the backups, newest first
#   ./restore.sh <backup file>       restore that one
#
# The app stops for a few seconds. The current data/ isn't deleted: it's
# moved to data.before-restore-<date>/ so a wrong restore can be undone.
# Voice recordings that aren't in the backup (the default) are kept.
set -e
cd "$(dirname "$0")"

backups=./backups
if [ -f .env ]; then
  dir=$(sed -n 's/^\(export \)\{0,1\}BACKUP_DIR=//p' .env | tail -n 1 | tr -d '"'"'"'\r')
  [ -n "$dir" ] && backups=$dir
fi

if [ -z "$1" ]; then
  echo "Backups in $backups (newest first):"
  ls -1t "$backups"/kd-translate-*.tar.gz 2>/dev/null || echo "  none yet"
  echo
  echo "Restore one with: ./restore.sh <file>"
  exit 0
fi

file=$1
[ -f "$file" ] || [ ! -f "$backups/$file" ] || file="$backups/$file"
if [ ! -f "$file" ]; then
  echo "No such file: $1"
  exit 1
fi
if ! tar -tzf "$file" data/backup-manifest.json >/dev/null 2>&1; then
  echo "$file isn't a KD Translate backup (or is damaged)."
  exit 1
fi

printf 'Replace data/ with %s? The app stops for a few seconds. [y/N] ' "$file"
read -r answer
case "$answer" in
  y|Y|yes|YES) ;;
  *) echo "Nothing changed."; exit 0 ;;
esac

stamp=$(date +%Y-%m-%d_%H%M%S)
old="data.before-restore-$stamp"

docker compose stop kd-translate
[ -d data ] && mv data "$old"
if ! tar -xzf "$file"; then
  echo "Restore failed; putting the previous data back."
  rm -rf data
  [ -d "$old" ] && mv "$old" data
  docker compose start kd-translate
  exit 1
fi
rm -f data/backup-manifest.json
# Recordings: if the backup doesn't have them, keep the current ones.
for d in audio images; do
  if [ ! -d "data/$d" ] && [ -d "$old/$d" ]; then
    mv "$old/$d" "data/$d"
  fi
done
docker compose start kd-translate

echo
echo "Restored from $file."
echo "The data from before is in $old/ -- delete it once everything looks right."
