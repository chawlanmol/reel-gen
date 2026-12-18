#!/bin/zsh
# Sunday reel, run by launchd (com.hotandbitter.weekly-reel). Runs Claude Code headless with Chrome
# (for the Instagram scout), Gmail and Drive. Log: ~/reels/weekly/logs/<date>.log
set -u
REPO="${0:A:h:h}"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DAY=$(date +%F); BASE="$HOME/reels/weekly"; mkdir -p "$BASE/logs" "$BASE/footage"
exec >>"$BASE/logs/$DAY.log" 2>&1
# keep the Mac awake for the whole run: the Drive wait and download too, not only the Claude step
# (a run started at 03:35 on battery slept until someone opened the Mac). -s holds only on mains power.
caffeinate -is -w $$ &
pmset -g batt | grep -q "AC Power" || echo "=== on battery: plug the Mac in, or it may sleep (lid closed) and stall the run"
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

# 1. footage: mirror the Drive folder (rclone) into ~/reels/weekly/footage
FID=$(/usr/bin/python3 -c "import json;print(json.load(open('$REPO/automation/weekly.json'))['drive_folder_id'])")
if [[ -n "$FID" ]] && command -v rclone >/dev/null; then
  # an exact mirror: clips removed from Drive leave the Mac too (moved to old-footage/<date>, never deleted).
  # Files still uploading are left for the next pass: wait until the folder is unchanged for 2 minutes.
  SYNC=(gdrive: "$BASE/footage" --drive-root-folder-id "$FID" --drive-shared-with-me=false
    --filter "- Finished reels/**" --filter "+ *.{mov,MOV,mp4,MP4,m4v,heic,HEIC,jpg,JPG,jpeg,png}" --filter "- *")
  prev=""; for i in {1..15}; do
    now=$(rclone lsl "${SYNC[@]}" 2>/dev/null | sort)
    [[ -n "$now" && "$now" == "$prev" ]] && break
    prev="$now"; sleep 120
  done
  rclone sync "${SYNC[@]}" --backup-dir "$BASE/old-footage/$RUN" --transfers 4 || echo "rclone failed"
fi
# this week's footage = clips in the folder that no earlier reel used (history.json)
NEW=$(/usr/bin/python3 - "$BASE" <<'EOF'
import json, os, sys
base = sys.argv[1]; h = os.path.join(base, "history.json")
used = json.load(open(h)).get("clips", {}) if os.path.exists(h) else {}
d = os.path.join(base, "footage")
print("\n".join(sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)) and not f.startswith(".") and f not in used)))
EOF
)
echo "=== new footage this week: $(echo -n "$NEW" | grep -c .) clips"
echo "$NEW"

# 1b. can this run upload? The gdrive remote needs full "drive" scope; drive.readonly downloads but can't upload.
DRIVE_UP="not checked"
if [[ -n "$FID" ]] && command -v rclone >/dev/null; then
  SCOPE=$(rclone config show gdrive 2>/dev/null | awk -F' = ' '$1=="scope"{print $2}')
  if [[ "$SCOPE" != "drive" ]]; then
    DRIVE_UP="NO: rclone remote gdrive has scope '${SCOPE:-unset}', not 'drive'. Fix on the Mac: rclone config update gdrive scope drive, then rclone config reconnect gdrive:"
  elif rclone mkdir "gdrive:Finished reels" --drive-root-folder-id "$FID"; then
    DRIVE_UP="OK (scope drive, Finished reels folder writable)"
  else
    DRIVE_UP="NO: rclone could not write to the Finished reels folder (see the log above this line)"
  fi
fi
echo "=== Drive upload: $DRIVE_UP"
# test runs: REEL_EMAIL_TO=addr automation/weekly.sh sends the email only there
TEST_NOTE=""
[[ -n "${REEL_EMAIL_TO:-}" ]] && TEST_NOTE="TEST RUN: email only $REEL_EMAIL_TO (not the recipients in weekly.json), subject starting [TEST]."
echo "=== ${TEST_NOTE:-normal run}"

# 2. Chrome must be open (logged in to Instagram) for the scout
open -ga "Google Chrome"; sleep 30

# 3. the run itself
cd "$REPO"
caffeinate -is timeout 4h claude -p --chrome --permission-mode acceptEdits \
  --allowedTools Bash Read Write Edit Glob Grep Skill ToolSearch \
    mcp__claude-in-chrome mcp__claude_ai_Gmail__send_message mcp__claude_ai_Google_Drive \
    mcp__claude-artifacts \
  <<< "$(cat automation/weekly_prompt.md)
Work folder for this run: ~/reels/weekly/$RUN (log ~/reels/weekly/logs/$DAY.log).
Drive upload check: $DRIVE_UP
NEW FOOTAGE (in ~/reels/weekly/footage, not used in any earlier reel; use only these):
${NEW:-NONE}
$TEST_NOTE"
echo "=== $(date) exit $?"
