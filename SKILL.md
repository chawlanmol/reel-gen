---
name: reel-gen
description: Turn the user's own raw clips and photos into a beat-cut vertical reel in the style of a reference reel. Analyse the reference, build an interactive storyboard (keep/remove, reorder, beats, speed, motion, look, transitions, title), then render the final 9:16 video. Use whenever the user shares a reference reel plus raw footage (uploads, a Drive folder or a folder on their Mac) and wants it edited "like this reel", asks for a storyboard before a video, or says reel-gen.
---

# reel-gen

Raw footage + a reference reel in, a finished 9:16 reel out, with the user steering every shot through a storyboard page before anything is rendered. Real footage only: the point is to show the real place, drink or moment, so never swap in AI-generated scenes unless the user explicitly asks for AI video (that is a different tool, e.g. Canva's video generator).

Scripts live in `scripts/` next to this file. They need ffmpeg (with zscale), Pillow, and npm (fonts). Keep everything for one reel in a work folder, e.g. `~/reels/<project>/`.

## The workflow

### 1. Collect what's needed, in one message
Ask once, as a short checklist, for whatever is missing:
- **Reference reel** link(s): the look, pacing and transitions to copy.
- **Song**: a reel that uses it, or its name. The song is added later inside Instagram, but its tempo sets the cut grid.
- **Raw footage**: attached here, a Google Drive folder, or a folder on their Mac (see `references/footage-sources.md`; some sources need sharing or copying first).
- **On-screen title**: place or brand name, area, a tagline (offer 2–3 options if they have none).
- Anything they already know they want or don't want (a shot, a length, a person not shown).

If the user has a style skill for their page (e.g. a coffee-page editor skill with grade, cover and caption rules), read it and follow its taste where the reference doesn't say otherwise. The user's explicit asks always win.

### 2. Read the reference reel
Follow `references/reference-reels.md`: step through the video frame by frame in Claude in Chrome and note shot count, shot length, which shots are held longer, transitions, camera movement, title text and position, and colour. Identify the song and look up its tempo. Summarise this in a few lines to the user; it becomes the brief.

### 3. Get the footage and look at it
Bring the files into the workspace (`references/footage-sources.md`), then:
```
python3 scripts/probe.py --work WORK <files or folders>
```
This drops exact duplicates (the same clip uploaded twice is common), reports length, fps and HDR, and writes contact sheets to `WORK/sheets/`. Read every sheet; you can't plan shots you haven't seen.

### 4. Draft the plan
Write `WORK/plan.json` (format and every option: `references/plan-format.md`). Map the reference's structure onto the user's clips:
- Open on the strongest image (the hook), close on something that loops well back to the opening.
- Alternate wide / detail / product / people the way the reference does; hold 2 beats where the reference holds.
- Pick in-points from the sheets: steady framing, readable signs, faces sharp.
- Don't repeat near-identical shots; a reel of 12–18 shots for ~15 s is typical.
- `beat` = seconds per beat of the song (60 / BPM; for slow ballads use the felt pulse, often around 0.85 s).
- Default each shot to `push-in`, `calm`, `cut`, speed 1, unless the reference clearly does otherwise.

### 5. Build and publish the storyboard
```
python3 scripts/storyboard.py WORK/plan.json --work WORK --out WORK/storyboard.html
```
Publish it as an artifact page (title "<Project> storyboard"). Every later version is a republish of the same artifact, so the user keeps one link. Tell the user in a few lines what the plan is (hook, holds, title) and how to use the page: change shots, then **Copy plan** and paste it here. Nothing is rendered until they say go.

### 6. Apply their changes
- **Pasted plan text (JSON)**: save it over `WORK/plan.json` as-is.
- **Instructions in words** ("remove 6, make 8 and 9 slow"): numbers mean the page's current numbering, which counts kept shots in order. Map them to shot ids from the current plan before editing, and say back which shots by name, because numbers shift after removals.
- **Choices they made on the page but didn't paste**: you can't see them (they live in their browser). Ask them to press Copy plan.
- "Slow" with no number means 0.6× and 2 beats. A photo can't be slowed; give it more beats instead and say so.
- Rebuild and republish the storyboard after every change so the page always matches the video.

### 7. Render, assemble, check, send
```
python3 scripts/render.py WORK/plan.json --work WORK           # per-shot clips, cached
python3 scripts/assemble.py WORK/plan.json --work WORK --out WORK/<Project>_reel_vN.mp4 --check WORK/check.jpg
```
Only changed shots re-render, so revisions take about a minute. Slow motion on 24/30 fps footage is motion-interpolated and takes longer (30–40 s per shot on 2 cores). For more than ~10 new shots, run `render.py` with `nohup … &` and poll the log. Read `check.jpg` (and frames at transitions if any) before sending. Send the MP4 with a one-line summary, and update the storyboard.

### 8. Music
Never put a commercial song into the file: you can't download it, and Instagram mutes reels with uploaded copyrighted audio. The reel is exported silent. Tell the user: open the song's reel, tap the audio name, then **Use audio**, pick this video, and drag the song start so a beat lands on the first cut. `assemble.py --audio` is only for audio the user owns or that's royalty-free.

## Defaults that matched what this user liked
- Calm, natural grade (`calm`): never brightened or pushed warm unless asked.
- Hard cuts on every beat; slow 4% push-in on every shot; slow-motion sections for a dreamy middle.
- Title on screen the whole reel: line 1 bold white capitals ("PLACE, AREA"), line 2 gold script tagline, upper third with a soft shade; `bottom` when the top of the opening frame is busy. Text stays inside the 3:4 crop that Instagram's profile grid shows (y 240–1680).
- File names: letters, digits, `_` and `-` only.

## Things that went wrong before (so they don't again)
- The same clip uploaded twice under different prefixes: `probe.py` dedupes by content.
- A Mac folder in another macOS user account can't be reached even with the computer linked. Ask the user to copy it to `/Users/Shared/…` or attach the files.
- A Drive folder "not found" means it isn't shared with the connected Google account.
- Instagram pages can't be fetched; use Claude in Chrome, or ask for a screen recording.
- In-point + length can run past the end of a short clip at slow speeds; `render.py` pulls the start earlier automatically, and fails loudly if a shot still comes up short.
- Fonts come from npm `@fontsource/*` (GitHub raw downloads are often blocked); `title.py` fetches them on first use.
