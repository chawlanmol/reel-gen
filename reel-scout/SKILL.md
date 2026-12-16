---
name: reel-scout
description: Find this week's trending coffee ASMR, coffee-making and cafe reels on Instagram for @hot.andbitter and send a ranked shortlist of direct reel links to use as references for reel-gen. Use when the user asks for trending reels, reference reels, "what's trending this week", a weekly scout, or says reel-scout.
---

# reel-scout

Finds reels, not songs: the week's top coffee and cafe reels on Instagram, each with a direct link, so the
user can pick one and say `reel-gen: make a reel like <link> from <footage folder>`.
Never re-post or download other people's reels for posting: they are references for pacing and structure only.

Hashtags and limits live in `scout.json`. Recipients of the weekly email: kapoornikita70@gmail.com and
chawlanmol@gmail.com.

## Way 1: the user's logged-in Chrome (works today)
Instagram only shows hashtag pages to logged-in users, so browse them in the user's Chrome (Claude in Chrome).
1. For each hashtag in `scout.json`, open `https://www.instagram.com/explore/tags/<tag>/`, wait ~4 s, and read
   the grid's links from the page (`a[href*="/p/"], a[href*="/reel/"]`). Read only what the page shows: do not
   call Instagram's internal APIs. Close the tab when done.
2. Save them as one line per hashtag, `<tag> <link> <link> ...`, in a file such as
   `~/reels/scout_<date>/links.txt`.
3. Rank: `<reel-gen>/.venv/bin/python reel-scout/scripts/rank.py links.txt --days 14 --top 12`.
   Post dates come from the links themselves; yt-dlp reads likes, comments, length and caption without login.
   It writes `reports/<date>.md` and skips reels already reported (`reports/seen.json`).
4. Read the list and drop anything off-topic (pets, celebrity interviews, non-coffee food). Group into
   **Coffee ASMR and coffee making** and **Cafe visits**.
5. Email it with Gmail (subject `Trending coffee reels - week of <date>`): each reel as a one-line description,
   account, likes, date, and the full instagram.com link; end with the reel-gen line above. Commit the report.

yt-dlp cannot read Chrome's cookies here (macOS blocks it), which is why the links come from the browser.

## Way 2: the official Instagram API (for the unattended cloud run)
`scripts/scout.py` does the whole thing without a browser: hashtag Top posts via the Graph API, analysis of
each reel with reel-gen's `reference.py` (shots, pace, BPM, drops), report and seen list. It needs
`IG_ACCESS_TOKEN` and `IG_USER_ID` (setup: `references/instagram-api.md`, free, ~30 min).
`pip install -r reel-scout/requirements.txt` and ffmpeg in the cloud.

## Weekly schedule
A cloud scheduled task, "Weekly trending coffee reels (@hot.andbitter)", runs every Sunday 10:00 India time
(https://claude.ai/code/routines/trig_01NL8NU5Beg286BabhnPYHFK). It uses Way 2, so until the API keys are in
the cloud environment it only emails a setup note; run Way 1 by hand in the meantime.
