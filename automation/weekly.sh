#!/bin/zsh
# Sunday reel, run by launchd (com.hotandbitter.weekly-reel). Runs Claude Code headless with Chrome
# (for the Instagram scout), Gmail and Drive. Log: ~/reels/weekly/logs/<date>.log
set -u
REPO="${0:A:h:h}"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DAY=$(date +%F); BASE="$HOME/reels/weekly"; mkdir -p "$BASE/logs" "$BASE/footage"
exec >>"$BASE/logs/$DAY.log" 2>&1
# one run at a time: the lock is the only check (the run itself must not look for other runs)
LOCK="$BASE/.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  if kill -0 "$(cat "$LOCK/pid" 2>/dev/null)" 2>/dev/null; then echo "=== $(date) another run holds the lock, exiting"; exit 0; fi
  rm -rf "$LOCK"; mkdir "$LOCK"
fi
echo $$ > "$LOCK/pid"; trap 'rm -rf "$LOCK"' EXIT
# a work folder per run: <date>, or <date>_2, _3 ... if today already ran
RUN="$DAY"; n=2; while [[ -e "$BASE/$RUN" ]]; do RUN="${DAY}_$n"; n=$((n+1)); done
export REEL_RUN="$RUN"
echo "=== $(date) weekly reel, work folder ~/reels/weekly/$RUN"

# 1. footage: mirror the Drive folder (rclone, read-only) into ~/reels/weekly/footage
FID=$(/usr/bin/python3 -c "import json;print(json.load(open('$REPO/automation/weekly.json'))['drive_folder_id'])")
if [[ -n "$FID" ]] && command -v rclone >/dev/null; then
  rclone copy gdrive: "$BASE/footage" --drive-root-folder-id "$FID" --drive-shared-with-me=false \
    --filter "- Finished reels/**" --filter "+ *.{mov,MOV,mp4,MP4,m4v,heic,HEIC,jpg,JPG,jpeg,png}" --filter "- *" --transfers 4 || echo "rclone failed"
fi

# 2. Chrome must be open (logged in to Instagram) for the scout
open -ga "Google Chrome"; sleep 30

# 3. the run itself
cd "$REPO"
caffeinate -is timeout 4h claude -p --chrome --permission-mode acceptEdits \
  --allowedTools Bash Read Write Edit Glob Grep Skill ToolSearch \
    mcp__claude-in-chrome mcp__claude_ai_Gmail__send_message mcp__claude_ai_Google_Drive \
    mcp__claude-artifacts \
  <<< "$(cat automation/weekly_prompt.md)
Work folder for this run: ~/reels/weekly/$RUN (log ~/reels/weekly/logs/$DAY.log)."
echo "=== $(date) exit $?"
