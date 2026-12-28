#!/bin/bash
# Nightly backup of a brainboard home, run by brainboard-backup.timer (see deploy/deploy.sh). By hand: deploy/backup.sh
#   ~/backups/nightly/<YYYY-MM-DD>/brainboard.db.gz   the database: a consistent snapshot (SQLite backup API), checked
#                                                     with PRAGMA integrity_check before it is compressed
#   ~/backups/nightly/<YYYY-MM-DD>/home/              everything else in the home (uploads, PDFs and their text, draft
#                                                     snapshots, trash, the JSON archive), as a hard-linked snapshot:
#                                                     files unchanged since the night before take no extra space
# Keeps the last $KEEP nights (default 14). Restore: stop the service, gunzip the .db over <home>/brainboard.db (remove
# brainboard.db-wal/-shm), copy home/ back, start it. Settings come from ~/.config/brainboard/server.env like the server's.
set -euo pipefail
umask 077
ENV_FILE=${BRAINBOARD_ENV:-$HOME/.config/brainboard/server.env}
[ -f "$ENV_FILE" ] && set -a && . "$ENV_FILE" && set +a
APP="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR=$(cd "$APP/brainboard" && BRAINBOARD_URL= python3 -c 'import core; print(core.HOME)')
DEST=${BRAINBOARD_BACKUPS:-$HOME/backups/nightly}
KEEP=${KEEP:-14}
DAY=$(date +%F)
OUT="$DEST/$DAY"
mkdir -p "$DEST"
chmod 700 "$DEST"
TMP="$DEST/.incoming-$DAY"
rm -rf -- "$TMP"
mkdir -p "$TMP"

# 1. the database
( cd "$APP/brainboard" && BRAINBOARD_URL= python3 cli.py backup "$TMP/brainboard.db" ) >/dev/null
ok=$(sqlite3 "$TMP/brainboard.db" "PRAGMA integrity_check;")
[ "$ok" = "ok" ] || { echo "backup: integrity check failed: $ok" >&2; exit 1; }
counts=$(sqlite3 "$TMP/brainboard.db" "SELECT (SELECT count(*) FROM projects)||' projects, '||(SELECT count(*) FROM records)||' records, '||(SELECT count(*) FROM notes)||' notes'")
gzip -9 "$TMP/brainboard.db"
gzip -t "$TMP/brainboard.db.gz"

# 2. the rest of the home, hard-linked against the last snapshot
PREV=$(ls -1d "$DEST"/20??-??-?? 2>/dev/null | grep -v "/$DAY\$" | tail -1 || true)
rsync -a --delete --exclude 'brainboard.db' --exclude 'brainboard.db-wal' --exclude 'brainboard.db-shm' \
      ${PREV:+--link-dest="$PREV/home"} "$HOME_DIR/" "$TMP/home/"

# 3. put it in place (a second run the same day replaces that day's backup), then drop the oldest
rm -rf -- "$OUT"
mv "$TMP" "$OUT"
ls -1d "$DEST"/20??-??-?? | head -n -"$KEEP" | while read -r old; do rm -rf -- "$old"; done

echo "backup: $OUT  ($counts; db $(du -h "$OUT/brainboard.db.gz" | cut -f1)); $(ls -1d "$DEST"/20??-??-?? | wc -l) nights kept, $(du -sh "$DEST" | cut -f1) in all"
