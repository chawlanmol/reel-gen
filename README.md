# reel-gen

A Claude skill that turns your own raw phone clips and photos into a beat-cut vertical reel (Instagram Reels, Shorts, TikTok) in the style of a reference reel, with an interactive storyboard you approve before anything is rendered.

## What it does

1. **Reads the reference reel** frame by frame: number of shots, pacing, held shots, transitions, title style, colour, and the song's tempo.
2. **Looks at your footage**: probes every clip, drops duplicate uploads, tone-maps iPhone HDR and draws contact sheets.
3. **Drafts a shot plan** that maps the reference's structure onto your clips.
4. **Publishes a storyboard page** with a real frame per shot. For each shot you can keep or remove it, move it, and set its length in beats, speed (0.5× to 2×), motion (push-in, push-out, static, pan), look (calm, natural, warm, cool, black and white) and the transition into the next shot (cut, dissolve, white flash, dip to black, slide, zoom, blur). You can also edit the on-screen title and the beat length.
5. **Renders the reel** once you approve: 1080×1920, 30 fps, every cut on the beat. It renders each shot separately and caches it, so a revision only re-renders the shots you changed.

Real footage only: the reel shows the real place and the real drink. The file comes out silent. You add the trending song inside Instagram with **Use audio**, so the reel isn't muted for copyright.

## Install

- **Claude (web, desktop, mobile):** zip this folder, or use the `.skill` file, and upload it where you manage skills in Claude's settings.
- **Claude Code:** copy this folder to `~/.claude/skills/reel-gen/` (for you) or `.claude/skills/reel-gen/` (for one project).

Then say something like: *"reel-gen: make my café clips look like this reel: <reel link>. Song from <reel link>. Footage is attached."*

## Requirements

- `ffmpeg` built with `zscale` (libzimg), for HDR tone-mapping
- Python 3 with `Pillow`, `fonttools` and `brotli`
- `npm` (fonts are fetched from `@fontsource` on first use)
- Optional: Claude in Chrome, to read Instagram reference reels (Instagram pages can't be fetched directly)

## Files

| Path | What it is |
|---|---|
| `SKILL.md` | The workflow Claude follows |
| `references/reference-reels.md` | How to read a reference reel and its song |
| `references/footage-sources.md` | Getting footage from uploads, Google Drive or a Mac folder |
| `references/plan-format.md` | The `plan.json` format behind the storyboard |
| `scripts/probe.py` | Probe clips, drop duplicates, draw contact sheets |
| `scripts/storyboard.py` | Build the interactive storyboard page |
| `scripts/render.py` | Render each shot on the beat grid (cached) |
| `scripts/assemble.py` | Join shots with cuts or transitions, add the title, write the MP4 |
| `scripts/title.py` | On-screen title overlay (bold capitals + gold script) |
| `scripts/common.py` | Shared helpers: looks, motions, transitions, beat grid |

## License

MIT. See `LICENSE`.
