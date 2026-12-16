#!/bin/zsh
# Sunday reel, run by launchd (com.hotandbitter.weekly-reel). Runs Claude Code headless with Chrome
# (for the Instagram scout), Gmail and Drive. Log: ~/reels/weekly/logs/<date>.log
set -u
REPO="${0:A:h:h}"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DAY=$(date +%F); BASE="$HOME/reels/weekly"; mkdir -p "$BASE/logs" "$BASE/footage"
exec >>"$BASE/logs/$DAY.log" 2>&1
echo "=== $(date) weekly reel"

# 1. footage: mirror the Drive folder (rclone, read-only) into ~/reels/weekly/footage
FID=$(/usr/bin/python3 -c "import json;print(json.load(open('$REPO/automation/weekly.json'))['drive_folder_id'])")
if [[ -n "$FID" ]] && command -v rclone >/dev/null; then
  rclone copy gdrive: "$BASE/footage" --drive-root-folder-id "$FID" --drive-shared-with-me=false \
    --exclude "Finished reels/**" --include "*.{mov,MOV,mp4,MP4,m4v,heic,HEIC,jpg,JPG,jpeg,png}" --transfers 4 || echo "rclone failed"
fi

# 2. Chrome must be open (logged in to Instagram) for the scout
open -ga "Google Chrome"; sleep 30

# 3. the run itself
cd "$REPO"
caffeinate -is timeout 4h claude -p --chrome --permission-mode acceptEdits \
  --allowedTools Bash Read Write Edit Glob Grep Skill ToolSearch \
    mcp__claude-in-chrome mcp__claude_ai_Gmail__send_message mcp__claude_ai_Google_Drive \
    mcp__claude-artifacts \
  < automation/weekly_prompt.md
echo "=== $(date) exit $?"
