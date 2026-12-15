---
name: reel-gen
description: Turn the user's own raw clips and photos into a beat-cut vertical reel in the style of a reference reel. Automatically reads the reference (song beats, drops, cuts), scores and labels the footage, picks and orders the best moments onto the beat, applies the brand profile (@hot.andbitter: fonts, colours, LUT, presets Cinematic / Coffee ASMR / Recipe Tutorial), and recommends an editable storyboard before rendering the final video. Use whenever the user shares a reference reel plus raw footage (uploads, a Drive folder or a folder on their Mac) and wants it edited "like this reel", asks for a storyboard before a video, or says reel-gen.
---

# reel-gen

Raw footage + a reference reel in, a finished 9:16 reel out, with the user steering every shot through a storyboard page before anything is rendered. Real footage only: the point is to show the real place, drink or moment, so never swap in AI-generated scenes unless the user explicitly asks for AI video (that is a different tool, e.g. Canva's video generator).

Scripts live in `scripts/` next to this file. Run them with the skill's own Python, `PY=<skill>/.venv/bin/python` (created once by `./setup.sh`: OpenCV, PySceneDetect, librosa, OpenCLIP, yt-dlp). They also need ffmpeg and npm (fonts). Keep everything for one reel in a work folder, e.g. `~/reels/<project>/`.

The brand lives in `brand-profile.json` next to this file: aspect ratio, default length, look/LUT, motion, transitions, title fonts and colours, audio levels, footage categories and the presets. Edit it there, not per reel.

## The workflow

### 1. Collect what's needed, in one message
Ask once, as a short checklist, for whatever is missing:
- **Reference reel**: a link (Instagram, TikTok, YouTube) or a screen recording of it. Its sound gives the beats; its edit gives the rhythm.
- **Raw footage**: attached here, a Google Drive folder, or a folder on their Mac (`references/footage-sources.md`). Any order, any number of clips.
- **Preset**: Cinematic, Coffee ASMR or Recipe Tutorial (default from the profile). Say what each means in a few words if they're unsure.
- **On-screen title**: line 1 defaults to the brand name; offer 2–3 taglines for line 2 if they have none.

### 2. One command: reference + footage → recommended plan and storyboard
```
$PY scripts/auto.py --work WORK --reference "<reel link or file>" --preset coffee-asmr \
    --project "<Project>" --line2 "<tagline>" <footage files or folders>
```
It runs, in order (each script also works alone):
- `reference.py`: downloads the reel (yt-dlp), finds the song's tempo, **every real beat timestamp**, energy and drops (librosa), every cut including dissolves, each shot's length in beats and what it shows (OpenCLIP). If the download fails, add `--cookies-from-browser chrome` or use a screen recording.
- `analyze.py`: dedupes, splits clips into scenes (PySceneDetect), scores every ~3 s window for sharpness, exposure, stability and composition (OpenCV), rejects blurry/shaky/badly exposed windows and near-duplicates, and labels each one (grinding, brewing, pouring, final reveal…). Cached per clip.
- `autoplan.py`: the reference sets the rhythm (number of shots, beats per shot), the preset sets the story order; each slot gets the best unused window of the right kind, fitted to its length (slowed down to 0.5× if short). Hook and drops get the strongest shots; the cut into a drop gets the profile's drop transition. ASMR shots keep their own sound. Up to 12 good spares are added unkept.
- `storyboard.py`: the page.

Takes about 1–3 minutes (most of it the first look at the footage).

### 3. Check the draft before showing it
The labels are a model's guesses, so look before you publish: read `WORK/reference_sheet.jpg` (the reference's shots, with beats) and the contact sheets in `WORK/sheets/`, and skim the plan printout. Fix in `WORK/plan.json`:
- a shot in the wrong step (e.g. a juice glass labelled "packaging"): swap in a better window or a spare;
- the hook must be the strongest image; the last shot the payoff (finished drink) that loops back;
- don't repeat near-identical framing back to back.
Correct the `label` too. Then rebuild: `$PY scripts/storyboard.py WORK/plan.json --work WORK --out WORK/storyboard.html`. Tell the user the brief in 2–3 lines (tempo, shot count, length, where the drops are).

### 4. Publish the storyboard
Publish it as an artifact page (title "<Project> storyboard"). Every later version is a republish of the same artifact, so the user keeps one link. Tell the user in a few lines what the plan is (hook, holds, drop, title) and how to use the page: change shots, add spares back, then **Copy plan** and paste it here. Nothing is rendered until they say go.

### 5. Apply their changes
- **Pasted plan text (JSON)**: save it over `WORK/plan.json` as-is.
- **Instructions in words** ("remove 6, make 8 and 9 slow"): numbers mean the page's current numbering, which counts kept shots in order. Map them to shot ids before editing, and say back which shots by name, because numbers shift after removals.
- **Choices they made on the page but didn't paste**: you can't see them (they live in their browser). Ask them to press Copy plan.
- "Slow" with no number means 0.6× and 2 beats. A photo can't be slowed; give it more beats instead and say so.
- Different preset or brand settings: re-run `autoplan.py` (fast; analysis is cached) or edit `brand-profile.json`.
- Rebuild and republish the storyboard after every change so the page always matches the video.

### 6. Render, assemble, check, send
```
$PY scripts/render.py WORK/plan.json --work WORK --jobs 4        # per-shot clips, cached
$PY scripts/assemble.py WORK/plan.json --work WORK --out WORK/<Project>_reel_vN.mp4 --check WORK/check.jpg
```
Only changed shots re-render. Slow motion on 24/30 fps footage is motion-interpolated and takes longer. Read `check.jpg` before sending. Send the MP4 with a one-line summary, and update the storyboard.

Sound: shots with `"audio": "original"` keep their own sound (grinder, pour) in the file. `--music` also mixes the reference song, offset so its beats land on the cuts and ducked under ASMR sounds: use that for a **private preview** to check the sync, or for music the user owns. `--audio FILE` mixes any other owned or royalty-free track.

### 7. Music
Never put a commercial song into a reel they post: Instagram mutes reels with uploaded copyrighted audio. Send the version without `--music` for posting, and tell the user: open the reference reel, tap the audio name, **Use audio**, pick this video, and set the song start so the first beat lands on the first cut (the plan's `music.start` says where that is in the song).

## Defaults that matched what this user liked
- Calm, natural grade (`calm`): never brightened or pushed warm unless asked.
- Hard cuts on every beat (the song's real beats, not a fixed grid); slow 4% push-in on every shot; slow-motion sections for a dreamy middle.
- Title on screen the whole reel: line 1 bold white capitals ("PLACE, AREA"), line 2 gold script tagline, upper third with a soft shade; `bottom` when the top of the opening frame is busy. Text stays inside the 3:4 crop that Instagram's profile grid shows (y 240–1680).
- File names: letters, digits, `_` and `-` only.

## Things that went wrong before (so they don't again)
- The same clip uploaded twice under different prefixes: `probe.py` dedupes by content.
- A Mac folder in another macOS user account can't be reached even with the computer linked. Ask the user to copy it to `/Users/Shared/…` or attach the files.
- A Drive folder "not found" means it isn't shared with the connected Google account.
- Instagram pages can't be fetched as web pages: `reference.py` downloads the video with yt-dlp; if that's refused, use `--cookies-from-browser chrome` or a screen recording. Claude in Chrome (`references/reference-reels.md`) is the manual fallback.
- Reference reels often join shots with dissolves over the same background; plain cut detectors miss them, so `reference.py` compares frames 0.27 s apart.
- ffmpeg without `zscale` (Homebrew's default build) can't tone-map iPhone HDR properly: `common.py` falls back to an approximate conversion that looks natural. For exact tone-mapping use an ffmpeg built with zimg.
- `xfade` needs both inputs on the same timebase; `assemble.py` pins everything to 1/30.
- 4K HEVC decoding is the slow part of analysis: frames are dropped to 4 fps before scaling and decoded with VideoToolbox.
- In-point + length can run past the end of a short clip at slow speeds; `render.py` pulls the start earlier automatically, and fails loudly if a shot still comes up short.
- Fonts come from npm `@fontsource/*` (GitHub raw downloads are often blocked); `title.py` fetches them on first use.
