---
name: reel-gen
description: Turn the user's own raw clips and photos into a beat-cut vertical reel that copies a reference reel exactly, then layers the user's changes on top. Automatically reads the reference (song beats and ticks, every cut, transitions, camera moves, colour, on-screen text, and effects like signs lighting up letter by letter, slabs of picture popping in, punch-ins and tone changes), scores and labels the footage, picks and orders the best moments onto the beat, applies the brand profile (@hot.andbitter: fonts, colours, LUT, presets Cinematic / Coffee ASMR / Recipe Tutorial), and recommends an editable storyboard before rendering the final video. Use whenever the user shares a reference reel plus raw footage (uploads, a Drive folder or a folder on their Mac) and wants it edited "like this reel", asks for a storyboard before a video, or says reel-gen.
---

# reel-gen

**The rule: copy the reference first, exactly, then change things on top.** The draft reproduces the reference's timing to the frame (so every cut and effect lands on the same beat, half beat or tick), its transitions, camera moves, colour, on-screen text and in-shot effects, on the user's footage. The brand profile (calm grade, push-in, brand title) is NOT applied over it; it is only used when the user asks for it or there is no reference. Missing an effect the reference has is a bug in the draft.

Raw footage + a reference reel in, a finished 9:16 reel out, with the user steering every shot through a storyboard page before anything is rendered. Real footage only: the point is to show the real place, drink or moment, so never swap in AI-generated scenes unless the user explicitly asks for AI video (that is a different tool, e.g. Canva's video generator).

Scripts live in `scripts/` next to this file. Run them with the skill's own Python, `PY=<skill>/.venv/bin/python` (created once by `./setup.sh`: OpenCV, PySceneDetect, librosa, OpenCLIP, yt-dlp). They also need ffmpeg and npm (fonts). Keep everything for one reel in a work folder, e.g. `~/reels/<project>/`.

The brand lives in `brand-profile.json` next to this file: aspect ratio, default length, look/LUT, motion, transitions, title fonts and colours, audio levels, footage categories and the presets. Edit it there, not per reel.

## The workflow

### 1. Collect what's needed, in one message
Ask once, as a short checklist, for whatever is missing:
- **Reference reel**: a link (Instagram, TikTok, YouTube) or a screen recording of it. Its sound gives the beats; its edit gives the rhythm.
- **Raw footage**: attached here, a Google Drive folder, or a folder on their Mac (`references/footage-sources.md`). Any order, any number of clips.
- **Preset**: Cinematic, Coffee ASMR or Recipe Tutorial (default from the profile). Say what each means in a few words if they're unsure.
- **On-screen title**: only if the reference has on-screen text (then their words go in its place, size, colour and animation) or they ask for one. A reference with no title gets no title.

### 2. One command: reference + footage → recommended plan and storyboard
```
$PY scripts/auto.py --work WORK --reference "<reel link or file>" --preset coffee-asmr \
    --project "<Project>" --line2 "<tagline>" <footage files or folders>
```
It runs, in order (each script also works alone):
- `reference.py` + `style.py`: downloads the reel (yt-dlp); the song's tempo, **every beat**, every sound hit (onsets), energy and drops (librosa); **every cut** frame-exact, including dissolves and fast montages (a cut every 0.1 s); and the reference's **style**, each with its exact time and where it falls in the song (`b12`, `b12+1/2`, `b12+1/4`):
  - transitions into each shot: cut, dissolve, flash, dip to black, **zoom-blur** (the picture smears into the cut), **match cut** (same place, new zoom or look);
  - camera move per shot (push-in/out, pan, static, and how much);
  - **text reveals**: lettering (a sign, or a caption) that goes dark and lights up letter by letter, line by line, read with on-device OCR (Apple Vision);
  - **slabs / panels**: vertical or horizontal windows of picture popping in one by one over a black or darkened frame, then opening to full frame;
  - **punch-ins** and **tone changes** (brightness, saturation, warmth jumping in one frame) inside a shot;
  - overlay text (words, place, size, colour, timing, type-on);
  - the reel's colour (grade);
  - `reference_strips.jpg`: every shot's first 1.6 s at 10 fps, one row per shot.
  It prints all of this as a list. If the download fails, add `--cookies-from-browser chrome` or use a screen recording.
- `analyze.py`: dedupes, splits clips into scenes (PySceneDetect), scores every ~3 s window for sharpness, exposure, stability and composition (OpenCV), rejects blurry/shaky/badly exposed windows and near-duplicates, and labels each one (grinding, brewing, pouring, final reveal…). Cached per clip.
- `autoplan.py` (`--style reference`, the default with a reference): one slot per reference shot with its **exact** length, so the reel runs on the reference's own clock (the song plays from 0, as it does there). Each slot copies its shot's transition, camera move, the reference's colour (`look: reference`) and its effects with their timing: a text reveal goes on the footage with the biggest readable lettering (OCR finds the user's own sign; if there is none it becomes a typed-on caption of their name in the same place), slabs, punch-ins and tone jumps go on the slot's footage, and a match cut continues the previous shot's footage in its new look. The preset only decides which footage goes where. `--style brand` is the old behaviour (profile look, push-in, drop flash, brand title). ASMR shots keep their own sound. Spares are added unkept.
- `storyboard.py`: the page.

Takes about 1–3 minutes (most of it the first look at the footage).

### 3. Check the draft before showing it
**First, the reference inventory.** Read `WORK/reference_strips.jpg` row by row next to the printed list, and write down every effect you can see: text appearing or lighting up, slabs/panels, flashes, zoom-blurs, punch-ins, speed changes, colour changes, overlay text, anything else. Every one must be in `reference.json` and in the plan (each shot's `effect` list, `transition`, `motion`, `texts`). If the strip shows something the list doesn't: say so, add it to the plan by hand with the reference's timing (seconds from the shot's start), and if it is a new kind of effect, add a detector for it to `style.py` so the next reference gets it automatically. Then render the reel and lay it next to the reference (`style.strips(...)` on both files with the reference's shots) to check that each effect happens on the same frame.

**Then the story, before any shot is picked.** A reel of a process must follow the process: the bag is shown
before it's opened, the beans are ground before they're brewed, the glass gets ice before the coffee goes in,
the topping comes last, the finished drink is the last shot. Run `$PY scripts/story.py sheet --work WORK` and
read every `WORK/story/timeline_N.jpg` (each clip in filming order, a frame a second, with the time it was
filmed). Write `WORK/story.json` (format in `story.py`): one step per action, in logical order, each with the
clip and the seconds where the action starts and where it is complete. Filming order is the first guide, but
logic wins over it (a retake, a shot grabbed later): a step that goes against filming order needs `why_order`.
**Every key action the footage shows must be a step**: for a drink, opening the pack, the beans into the
grinder (or the grind), each pour into the glass (ice, syrup, coffee, milk, topping), and the finished drink. A
step's `what` describes what the frames show, checked against the sheet (syrup is not ice; a hand on the scale is
not grinding), and its in/out span the action itself, not the moment before or after it (the bag tearing open,
not the bag held up afterwards). Leave out what breaks the story (a second, different drink; a finished drink followed by an empty glass;
near-identical shots; clips under 2 s with no action) and say why in `notes`. The last step is the `payoff`.
`$PY scripts/story.py check --work WORK` must pass, then re-run `autoplan.py`: it fills the reference's shots
in story order, gives long actions the long shots, keeps every action whole (slowed, or up to 1.5× faster;
if still too long the start is cut and the completion kept), and puts an effect on a shot only where it fits.

After rendering, `$PY scripts/story.py verify --work WORK --video <reel>.mp4` and read `WORK/story/final_N.jpg`:
each shot must show its step with the action complete, every key action the footage has must be in the reel, nothing may be used before it exists or appear undone
after it's done, and the last shot is the payoff. Fix story.json and re-plan until it reads right.

Then the footage. The labels are a model's guesses, so look before you publish: the contact sheets in `WORK/sheets/` and the plan printout. Fix in `WORK/plan.json`:
- a shot in the wrong step (e.g. a juice glass labelled "packaging"): swap in a better window or a spare;
- the hook must be the strongest image; the last shot the payoff (finished drink) that loops back;
- don't repeat near-identical framing back to back.
Correct the `label` too. Then rebuild: `$PY scripts/storyboard.py WORK/plan.json --work WORK --out WORK/storyboard.html`. Tell the user the brief in a few lines: tempo, shot count, length, and **the list of effects copied, with when they happen** (e.g. "0.3–1.3 s: your sign lights up letter by letter on the ticks; 1.6/1.9/2.2 s: three vertical slabs pop in"). Say plainly if any effect couldn't be copied and why.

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

**4K and cinematic effects.** Edit and check at `quality: draft` (1080p, fast); render the reel that gets posted
with `"quality": "4k"` in the plan (2160×3840, 10-bit, HDR tone-mapped properly: `brew install ffmpeg-full`,
which `common.py` picks up by itself) and `--jobs 2` (4K shots are big). Add `--master WORK/<Project>_master.mov`
for a ProRes master. On top of the copied reference, the plan can add (fields in references/plan-format.md):
- **Look:** `finish` for the whole reel (film LUT, halation, bloom, vignette, grain); per-shot `look: lut:<name>`.
  With a reference, keep its colour (`look: reference`) and use only the texture finish (no `lut`).
- **Motion:** `ramp` speed ramps, `whip-*` transitions, `shake` on an impact or a drop, punch-ins.
- **Subject:** `subject: bg-blur | color-pop`, `text-behind` (the place's name behind the person or cup).
- **Overlays and text:** `overlay: steam | snow | dust | bokeh | light-leak | flare`, and `texts` with
  `"anim": "word-on"` for captions that build word by word (on `ticks`, or over the first half of their time).
Use them where they fit the story, not everywhere: steam on a hot cup, a light leak or flare into the reveal, a
ramp on a pour, bg-blur on a person holding the drink, a text-behind title on the hero shot. Never cover a
reference effect with one. Say in the summary which cinematic effects you added and where. Render time at 4K is
roughly 30–90 s per shot plus 2–4 min to assemble a 15 s reel on an M3.

**SEO keywords (on by default for posted reels).** Before assembling, write 5–8 keywords people would search for
this reel (place + area, area + "cafe", city + "cafes", the drink, the occasion), and set them:
`$PY scripts/seo.py set WORK/plan.json --keywords "Belaku Coffee Jayanagar, Jayanagar cafe, Bangalore cafes, ..."`.
`assemble.py` then burns them in as faint text (40% white) in the bottom strip that Instagram's caption and audio
name cover, outside the profile grid's 3:4 crop. After assembling, `$PY scripts/seo.py check <reel>.mp4 --plan
WORK/plan.json` must read every keyword on at least half the frames (OCR); if not, raise `--opacity` 0.05 at a time.
Give the user the printed caption line too: the same keywords go visibly in the caption's first line and as a
`[...]` line at its end. Tell them plainly the hidden text is an experiment: it helps Instagram know where and to
whom to show the reel first, it doesn't make a reel spread (the hook and shares do), and on some phones the
strip may show faintly under the caption.

Sound: shots with `"audio": "original"` keep their own sound (grinder, pour) in the file. `--music` also mixes the reference song, offset so its beats land on the cuts and ducked under ASMR sounds: use that for a **private preview** to check the sync, or for music the user owns. `--audio FILE` mixes any other owned or royalty-free track.

### 7. Music
Never put a commercial song into a reel they post: Instagram mutes reels with uploaded copyrighted audio. Send the version without `--music` for posting, and tell the user: open the reference reel, tap the audio name, **Use audio**, pick this video, and set the song start to the plan's `music.start` (0 for a reference-style plan: the song starts where the reference's does, so every effect lands on its tick).

## Auto mode (unattended: `/reel-gen auto`, or the Sunday job)
When the skill is run with `auto` (or by `automation/weekly.sh`), nobody is watching: never ask questions, make
the sensible choice, skip the storyboard approval, and always finish with the email. Settings come from
`automation/weekly.json` (Drive footage folder, recipients, preset, project, quality, finish). Work folder `~/reels/weekly/<date>/`;
history `~/reels/weekly/history.json`: `{"references": [links used], "clips": {"<file>": "<date first used>"}}`.

1. **Download the raw footage** from the Drive folder (`drive_folder_id`) into `~/reels/weekly/footage`
   (weekly.sh mirrors the folder before starting, waiting until uploads finish; clips removed from Drive are
   moved out to `~/reels/weekly/old-footage/`). **Use only the clips in the prompt's NEW FOOTAGE list**: the
   week's footage, i.e. files in the Drive folder that no earlier reel used. Pass just those files to the
   scripts, never the whole footage folder; an old clip never fills a gap. NEW FOOTAGE is NONE: make no reel;
   email that no new footage was added to the Drive folder this week (and the top 5 trending reels), then stop.
2. **Find this week's trending reels** with the reel-scout skill (Way 1, in Chrome), and **pick one that suits
   the footage**: cut to music (not talking, tutorial or song-less ASMR), 6–40 s, several shots, matching the
   footage (cafe visit for cafe footage, coffee making for coffee footage), not in history.references; the most
   liked that fits. Run `reference.py` on it first; fewer than 4 shots or no beat → take the next.
   Scout fresh on every run: reuse a report only if it was made today. Chrome unreachable → use the newest
   report in `reel-scout/reports/` and say so in the email, with its date.
3. **Make the reel in that reference's style and check it**: steps 2, 3 and 6 above with `--style reference`
   (copy the reference exactly first): read `reference_strips.jpg` against the effect list; **write the story
   (story.py sheet → story.json → story.py check) and re-plan from it**; check the footage choices, render, assemble with `--check` and read `check.jpg` (fix and re-render if broken), and make
   the `--music` preview too. **Render the final reel in 4K** (`"quality": "4k"`, the texture finish
   `{"halation": 0.25, "bloom": 0.1, "vignette": 0.2, "grain": 0.25}`, and 2–4 cinematic effects where they fit
   the story: see "4K and cinematic effects"); draft at 1080p while checking, and list the effects in the email. Set SEO keywords first (seo.py set: café/place, area, city, drink, occasion) and
   pass `seo.py check`; put the caption line in the email. Then `story.py verify` and read the sheets: if any shot is out of order,
   incomplete or not what its step says, fix story.json, re-plan, re-render. Don't upload a reel that fails it. Files `<Project>_<date>.mp4` and `<Project>_<date>_preview_with_song.mp4`.
4. **Upload the reel and the preview with the song**, the original files, never re-encoded smaller, to the
   subfolder `Finished reels` inside the same Drive folder (the footage download skips it, so reels never come
   back as raw clips): `rclone copy <file> "gdrive:Finished reels" --drive-root-folder-id <drive_folder_id>`
   (rclone creates the subfolder; it needs the `gdrive` remote with full `drive` scope). Then get each file's
   link: `rclone link "gdrive:Finished reels/<file>" --drive-root-folder-id <drive_folder_id>` (a full
   https://drive.google.com/... URL, shared to anyone with the link). The prompt's "Drive upload check" line says
   whether rclone can write: if it says NO, don't try rclone; upload through Chrome at drive.google.com (the
   original file, with the Chrome file-upload tool, never re-encoded) and copy each file's share link from Drive.
5. **Email both recipients** (Gmail), subject `Sunday reel - <date>`, **with a Drive link for each uploaded
   file, written out in full (https://drive.google.com/...), at the top under "THE REEL"**. The Gmail tool's
   `attachments[].content` needs the actual base64 file bytes (a `sha256:<hash>:<path>` file reference is
   rejected: "an attachment's content is a file reference starting with sha256:, not the file itself" — an
   older version of this tool accepted that shorthand, this one doesn't), and a 19–20 MB reel is ~26 MB of
   base64 text, too large to paste into one tool call — so don't attempt the attachment; the Drive links are
   the delivery. Never shrink a file to make it fit. Check the draft before sending: no Drive link means the
   reel is missing, so fix the upload first. If the upload itself failed (not just the attachment), send anyway
   with "REEL NOT ATTACHED" at the top, the file paths on the Mac, the exact error, and the fix (for a Drive
   scope problem: `rclone config update gdrive scope drive`, then `rclone config reconnect gdrive:`). Plain-text
   body: what the reel is in 1–2 lines, the Drive links, the reference reel and its account, the effects copied, how to post it (open the
   reference reel, tap the audio name, Use audio, pick this video, song start 0), and the week's top 5 trending
   reels. If any step failed and couldn't be fixed, still send it, saying what failed and the log path
   (`~/reels/weekly/logs/<date>.log`).

Then update history.json, and commit the scout report to main and push.

## Defaults that matched what this user liked
- **With a reference: copy it exactly first** (timing, transitions, moves, colour, text, effects), then layer their changes. The items below are the brand style: for reels without a reference, or when they ask for the brand look on top.
- Calm, natural grade (`calm`): never brightened or pushed warm unless asked.
- Hard cuts on every beat (the song's real beats, not a fixed grid); slow 4% push-in on every shot; slow-motion sections for a dreamy middle.
- Brand title, when wanted, on screen the whole reel: line 1 bold white capitals ("PLACE, AREA"), line 2 gold script tagline, upper third with a soft shade; `bottom` when the top of the opening frame is busy. Text stays inside the 3:4 crop that Instagram's profile grid shows (y 240–1680).
- File names: letters, digits, `_` and `-` only.

## Things that went wrong before (so they don't again)
- The same clip uploaded twice under different prefixes: `probe.py` dedupes by content.
- A Mac folder in another macOS user account can't be reached even with the computer linked. Ask the user to copy it to `/Users/Shared/…` or attach the files.
- A Drive folder "not found" means it isn't shared with the connected Google account.
- Instagram pages can't be fetched as web pages: `reference.py` downloads the video with yt-dlp; if that's refused, use `--cookies-from-browser chrome` or a screen recording. Claude in Chrome (`references/reference-reels.md`) is the manual fallback.
- Reference reels often join shots with dissolves over the same background; plain cut detectors miss them, so `reference.py` compares frames 0.27 s apart.
- ffmpeg without `zscale` (Homebrew's default build) can't tone-map iPhone HDR properly: `common.py` falls back to an approximate conversion. `brew install ffmpeg-full` (keg-only, installed next to the normal one) has it, and `common.py` puts it first on PATH for every script. Installing it can upgrade shared libraries (x265) and break the normal `ffmpeg` until `brew upgrade ffmpeg`.
- At 4K, full-frame overlay PNGs re-read every frame made assembling take minutes: overlays are cropped to what they draw and decoded once. `fx.py` streams frames (a 4K shot held in memory is several GB).
- `xfade` needs both inputs on the same timebase; `assemble.py` pins everything to 1/30.
- 4K HEVC decoding is the slow part of analysis: frames are dropped to 4 fps before scaling and decoded with VideoToolbox.
- In-point + length can run past the end of a short clip at slow speeds; `render.py` pulls the start earlier automatically, and fails loudly if a shot still comes up short.
- Fonts come from npm `@fontsource/*` (GitHub raw downloads are often blocked); `title.py` fetches them on first use.
- The first version only looked at one frame from the middle of each reference shot, so everything happening *inside* shots was missed (a sign lighting up letter by letter, slabs popping in, a cool-to-warm match cut, a fast montage), and the brand style replaced the reference's. Now `style.py` reads the reference at 30 fps, and the strips must be checked against the plan every time.
- Effects step on the reference's own picture timing, not on detected sound onsets: the song plays from the same point, so copying the frames copies the sync.
- A sign going dark or a tone change is not a cut: cuts need the picture's structure to change, not just its light (`style.same_structure`, `style.relate`).
- Slabs often sit over the same scene darkened almost to black, not pure black, and night skies are dark too: slabs are bright bands with straight long sides whose short ends stop inside the frame.
- A caption typed on over the picture also "grows" letter by letter, like a sign lighting up. It's a caption
  when the same words stay on the same line through a cut; then it's copied as overlay text, not put on a
  sign in the footage (the first auto run lit up a PHILIPS logo instead of typing "Coffee Of The Day").
  Caption colour is read from the pixels that stay still while the picture behind them changes.
- Test run 2 got the order right but swapped key actions for moments next to them (the bag held up instead of
  torn open, a hand on the scale instead of the beans going into the grinder) and called syrup "ice"; and it
  emailed without the reel, wrongly thinking Gmail needs the file inline (a sha256:<hash>:<path> reference used
  to work for that). Test run 3: the Gmail tool no longer accepts that shorthand ("an attachment's content is a
  file reference starting with sha256:, not the file itself") and a 19–20 MB reel is too much base64 text to
  paste into one tool call, so the attachment is out of reach here — the Drive links under "THE REEL" are the
  delivery now, not a belt-and-suspenders extra.
- Test run 3 also force-fit a one-off, low-confidence "text reveal" reading onto the footage: a background shop
  decal OCR'd as a single garbled frame, really noise from the same caption already copied as overlay text. Taking
  it at face value would have opened the reel on an unrelated, off-brand cup shot (a different cafe's logo,
  filmed on a different day, the only "legible sign" in the footage). A text-reveal detection with one tick and
  `dark_from` already lit (not actually lighting up from dark) is suspect; check what it's reading against the
  reel's own overlay caption before forcing footage to match it.
- The first auto run ordered shots by guessed category (packaging, grinding, pouring...) and by which clip suited
  an effect: the finale opened the reel, a bag was shown, ground, then opened, an empty glass came after a
  finished drink, and actions were cut mid-way. Now the story (story.py) decides the order and keeps actions whole.
- A text reveal needs the lettering lifted off the wall: the wall is the dominant colour around it, fitted as a smooth surface; overlapping text boxes give the letters to the smaller (inner) box.
