This is the unattended Sunday reel run for @hot.andbitter. Nobody is watching: never ask questions, make the
sensible choice, and finish with an email either way. Settings: automation/weekly.json. Work folder:
~/reels/weekly/<today's date>/. History: ~/reels/weekly/history.json (create it if missing):
{"references": [links used], "clips": {"<file name>": "<date first used>"}}.

1. Scout (skill reel-scout, Way 1, in Chrome): collect this week's links from the hashtag pages in
   reel-scout/scout.json, rank them with rank.py, and read the report. Close the tabs you opened.
   If Chrome isn't reachable, use the newest report in reel-scout/reports/ instead and say so in the email.

2. Pick ONE reference: a reel that is music-cut (not a talking or tutorial reel, not pure ASMR with no song),
   about 6-40 s, with several shots, whose content suits the footage (a cafe visit for cafe footage, coffee
   making for coffee footage), and not in history.references. Prefer the most liked that fits.
   Download and analyse it with reel-gen's reference.py first; if it has fewer than 4 shots or no beat, take the next.

3. Footage: ~/reels/weekly/footage (already synced from Drive). Prefer clips not in history.clips (new this
   week); fill with older clips only if needed. If the folder is empty, stop and email that the Drive folder
   has no footage (or isn't synced), with the log path.

4. Make the reel with the reel-gen skill end to end, reference style (copy the reference exactly first):
   auto.py with --reference <link> --preset and --project from weekly.json, then follow its SKILL.md step 3
   (read reference_strips.jpg against the effect list, fix the plan, check footage choices), render.py,
   assemble.py with --check (read check.jpg and fix anything broken, then re-render), and also a
   --music preview. Name files <Project>_<date>.mp4 (letters, digits, _ and - only).

5. Deliver: upload the posting version (no music) and the preview with the song to Google Drive, in the
   footage folder itself (weekly.json drive_folder_id), inside its subfolder named upload_subfolder
   ("Finished reels"; create it there if missing; the sync skips it so reels never come back as footage), and email both recipients with
   Gmail. Subject "Sunday reel - <date>". Body (plain text): what the reel is (1-2 lines), the Drive links,
   the reference reel link and its account, the effects copied, and how to post it: open the reference reel,
   tap the audio name, Use audio, pick this video, song start 0. Add the top 5 of the week's scout list at the end.

6. Update history.json (reference + clips used). Commit reel-scout/reports changes to main and push.
   If anything failed that you could not fix, still send the email, saying what failed and the log path
   (~/reels/weekly/logs/<date>.log).
