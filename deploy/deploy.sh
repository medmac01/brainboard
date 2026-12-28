#!/bin/bash
# Usage: deploy/deploy.sh [user@host] [--asr]   — sync code to ~/apps/brainboard and restart the user service.
#   Default host: medmac@lab.um6pmisc.me (sraqzit). The ASR unit is only restarted when asr/ or its unit file
#   changed (restarting it reloads the model), or with --asr. After the restart the deployed files are checked
#   against the local ones, so a sync that silently copied nothing fails loudly.
# First run on the host: create ~/.config/brainboard/server.env (chmod 600) with
#   BRAINBOARD_PASSWORD=…  BRAINBOARD_HOST=0.0.0.0  BRAINBOARD_PORT=2001
#   BRAINBOARD_HOME=/home/<user>/.local/share/brainboard   (older installs: BRAINBOARD_DATA=…/board.json still works)
# Library chat (optional): BRAINBOARD_LLM_URL=http://127.0.0.1:20128/v1 (any OpenAI-compatible endpoint),
#   BRAINBOARD_LLM_KEY=… if it needs one, BRAINBOARD_LLM_MODEL=default model id
# Day recaps (optional): BRAINBOARD_RECAP_URL=http://127.0.0.1:20129/v1, BRAINBOARD_RECAP_KEY=… if it needs one,
#   BRAINBOARD_RECAP_MODEL (default gpt-5.6-luna). Without them the Recap page lists the day's facts only.
# Voice input (optional): BRAINBOARD_ASR_URL=http://127.0.0.1:8010/v1/audio/transcriptions, plus HTTPS so browsers
#   allow the mic: BRAINBOARD_TLS_PORT=2002 BRAINBOARD_TLS_CERT=… BRAINBOARD_TLS_KEY=…
#   If ~/miniconda3/envs/qwen3-asr exists, the brainboard-asr unit (asr/server.py) is installed too.
# A nightly backup is installed too (brainboard-backup.timer, 03:30: deploy/backup.sh into ~/backups/nightly, 14 nights).
set -euo pipefail
HOST=medmac@lab.um6pmisc.me; ASR=0
for a in "$@"; do case "$a" in --asr) ASR=1 ;; -h|--help) sed -n 2,15p "$0"; exit 0 ;; *) HOST=$a ;; esac; done
cd "$(dirname "$0")/.."

changed=$(rsync -az --delete --itemize-changes --exclude .git --exclude data/ --exclude __pycache__ --exclude video/ --exclude .DS_Store ./ "$HOST:apps/brainboard/")
echo "${changed:-(no file changes)}"
grep -qE ' (asr/|deploy/brainboard-asr\.service)' <<<"$changed" && ASR=1

ssh "$HOST" ASR=$ASR bash -s <<'EOS'
set -e
mkdir -p ~/.config/systemd/user && cp ~/apps/brainboard/deploy/brainboard.service ~/.config/systemd/user/
cp ~/apps/brainboard/deploy/brainboard-backup.service ~/apps/brainboard/deploy/brainboard-backup.timer ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now brainboard brainboard-backup.timer && systemctl --user restart brainboard
sleep 1 && systemctl --user --no-pager status brainboard | head -5
if [ -d ~/miniconda3/envs/qwen3-asr ]; then
  cp ~/apps/brainboard/deploy/brainboard-asr.service ~/.config/systemd/user/ && systemctl --user daemon-reload
  systemctl --user enable --now brainboard-asr
  if [ "$ASR" = 1 ]; then systemctl --user restart brainboard-asr
    echo "brainboard-asr restarted (model loads in the background; see journalctl --user -u brainboard-asr)"
  else echo "brainboard-asr left running (asr/ unchanged; pass --asr to force)"; fi
fi
EOS

# verify: deployed files match local ones
files="brainboard/index.html brainboard/login.html brainboard/accounts.py brainboard/server.py brainboard/core.py brainboard/cli.py brainboard/library.py brainboard/files.py brainboard/drafts.py brainboard/chat.py brainboard/notify.py brainboard/recap.py brainboard/db.py brainboard/search.py brainboard/static/manifest.webmanifest brainboard/static/icon-180.png brainboard/static/icon-192.png brainboard/static/icon-512.png brainboard/static/bricolage-5.3.2-latin.woff2 brainboard/static/bricolage-5.3.2-latin-ext.woff2"
local_sums=$(for f in $files; do printf '%s  %s\n' "$(shasum -a 256 "$f" | cut -d' ' -f1)" "$f"; done)
remote_sums=$(ssh "$HOST" "cd ~/apps/brainboard && sha256sum $files")
if [ "$local_sums" != "$remote_sums" ]; then
  echo "DEPLOY MISMATCH: files on $HOST differ from local:" >&2; diff <(echo "$local_sums") <(echo "$remote_sums") >&2; exit 1
fi
ssh "$HOST" 'systemctl --user is-active --quiet brainboard' || { echo "brainboard is not running on $HOST" >&2; exit 1; }
echo "deployed to $HOST: files verified, brainboard active"
