# reel-gen

A Claude skill that turns your own raw phone clips and photos into a beat-cut vertical reel (Instagram Reels, Shorts, TikTok) in the style of a reference reel. Share a reference reel and your footage; it recommends a storyboard you can edit, then renders exactly that.

## What it does

1. **Reads the reference reel automatically**: downloads it, finds the song's tempo, every real beat, energy and drops (librosa), every cut including dissolves, each shot's length in beats and what it shows (OpenCLIP).
2. **Looks at your footage**: drops duplicate uploads, splits clips into scenes (PySceneDetect), scores every few seconds for sharpness, exposure, stability and composition (OpenCV), rejects blurry, shaky and badly exposed moments and near-duplicates, and labels what each shows (beans, grinding, brewing, pouring, final reveal…).
3. **Recommends a plan**: the reference's rhythm, the preset's story order, the best moment for every slot, fitted to the beat (slowed if needed). The strongest shots go on the hook and the drops.
4. **Applies your brand profile** (`brand-profile.json`): aspect ratio, length, look or LUT, motion, transitions, title fonts and colours, audio levels and presets (Cinematic, Coffee ASMR, Recipe Tutorial).
5. **Publishes a storyboard page** with a real frame per shot. For each shot you can keep or remove it, swap in spares, move it, and set its length in beats, speed, motion, look, sound (mute or original ASMR) and the transition into the next shot.
6. **Renders the reel**: cuts on the song's real beats, original clip sound where chosen, title in the brand style. Only changed shots re-render.

Real footage only. The reel you post doesn't contain the trending song: you add it in Instagram with **Use audio**, so the reel isn't muted. A private preview with the song (`--music`) is there to check the sync.

## Install

- **Claude Code:** copy this folder to `~/.claude/skills/reel-gen/`, then run `./setup.sh` once (a private Python env with OpenCV, PySceneDetect, librosa, OpenCLIP and yt-dlp, about 1 GB, plus the CLIP model).
- **Claude (web, desktop, mobile):** zip this folder and upload it where you manage skills; `setup.sh` runs on first use.

Then say something like: *"reel-gen: make my coffee clips look like this reel: <reel link>, coffee ASMR preset. Footage is in ~/Movies/brew."*

Or run it yourself:
```
.venv/bin/python scripts/auto.py --work ~/reels/moka --reference "<reel link>" --preset coffee-asmr ~/Movies/brew
```

## Requirements

- `ffmpeg` (with `zscale` for exact HDR tone-mapping; without it an approximate conversion is used)
- Python 3.10+ (`setup.sh` uses `uv` if present, else `python3 -m venv`)
- `npm` (fonts are fetched from `@fontsource` on first use)

## Files

| Path | What it is |
|---|---|
| `SKILL.md` | The workflow Claude follows |
| `brand-profile.json` | Brand identity and presets (fonts, colours, LUT, aspect, pacing, categories) |
| `setup.sh`, `requirements.txt` | One-time install |
| `references/plan-format.md` | The `plan.json` format behind the storyboard |
| `references/reference-reels.md` | Reading a reference reel by hand (fallback) |
| `references/footage-sources.md` | Getting footage from uploads, Google Drive or a Mac folder |
| `scripts/auto.py` | One command: reference + footage → plan + storyboard |
| `scripts/reference.py` | Beats, drops, cuts and shot content of the reference reel |
| `scripts/analyze.py` | Score, dedupe, split and label the footage |
| `scripts/autoplan.py` | Pick and order footage onto the beat |
| `scripts/vision.py` | OpenCLIP helper |
| `scripts/probe.py` | Probe clips, drop duplicates, draw contact sheets |
| `scripts/storyboard.py` | Build the interactive storyboard page |
| `scripts/render.py` | Render each shot on the beat grid (cached) |
| `scripts/assemble.py` | Join shots, add title and sound, write the MP4 |
| `scripts/title.py` | On-screen title overlay in the brand style |
| `scripts/common.py` | Shared helpers: looks, motions, transitions, beat grid, brand profile |

## License

MIT. See `LICENSE`.

## reel-scout

`reel-scout/` is a companion skill that finds the week's trending coffee ASMR and cafe reels on Instagram and emails direct links to use as references here. See `reel-scout/SKILL.md`.
