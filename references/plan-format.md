# plan.json

One file describes the whole reel. The storyboard page reads it and gives it back (Copy plan), and `render.py` / `assemble.py` render exactly what it says. Shot order in the file is the reel's order; shots with `"keep": false` stay in the file (so they can be added back) but aren't rendered.

```json
{
  "project": "Belaku Christmas",
  "profile": "/abs/path/reel-gen/brand-profile.json",
  "preset": "coffee-asmr",
  "beat": 0.857,
  "beat_times": [0, 0.851, 1.712, 2.566],
  "music": {"file": "/abs/WORK/reference_audio.m4a", "start": 0.673},
  "fps": 30,
  "title": {"line1": "BELAKU COFFEE, JAYANAGAR", "line2": "light, coffee and Christmas", "pos": "top"},
  "shots": [
    {"id": "s1", "label": "The order", "file": "/abs/path/IMG_7905.MOV", "in": 5.15,
     "beats": 2, "speed": 0.8, "motion": "push-in", "look": "calm", "transition": "cut", "audio": "original",
     "keep": true, "info": "pouring · quality 0.91", "note": ""},
    {"id": "s2", "label": "Photo moment", "file": "/abs/path/IMG_7919.jpg", "in": 0,
     "beats": 2, "motion": "push-in", "look": "calm", "transition": "dissolve", "keep": true, "fx": 0.24}
  ]
}
```

| Field | Meaning |
|---|---|
| `profile` | The brand profile (fonts, colours, LUT, aspect, audio levels). Optional; without it the house defaults apply. |
| `preset` | The profile preset the plan was drafted with (`cinematic`, `coffee-asmr`, `recipe-tutorial`). Informational. |
| `beat` | Seconds per beat of the song (median). Every shot lasts a whole number of half-beats, so cuts land on the beat. |
| `beat_times` | The song's real beat timestamps from `reference.py`, with 0 = the reel's start. When present, cuts land on these (songs drift; a fixed grid doesn't). Changing `beat` on the storyboard removes them and switches to a steady grid. |
| `music` | The reference song and where in it the reel starts (its first beat). Used only by `assemble.py --music`, and as the "Use audio" start point in Instagram. |
| `quality` | `draft` (default: 1080×1920, 8-bit H.264, fast) or `4k` (2160×3840, 10-bit: ProRes shot clips, final 10-bit HEVC at 60 Mb/s, tagged hvc1). Use draft while editing, 4k for the reel that gets posted. `assemble.py --master X.mov` also writes a ProRes 422 HQ master. |
| `finish` | Reel-wide film finish, applied after the shots are joined and under all text: `film` (warm film LUT, halation, bloom, vignette, grain), `soft` (cafe-mocha LUT, bloom), `punchy` (teal-orange LUT), `clean` (light grain and vignette), or a dict `{lut, halation, bloom, vignette, grain}` (0–1 each; `lut` a bundled name or a .cube path). With a reference, leave `lut` out (its colour is already copied by `look: reference`) and use only the texture: `{"halation": 0.25, "vignette": 0.2, "grain": 0.25}`. |
| `seo` | `{keywords: [...], opacity: 0.4, size: 26}`: search keywords burned in faintly at the very bottom for the whole reel (`seo.py`). Omit for none. |
| `title.pos` | `top` or `bottom`. Leave both lines empty for no title. |
| `id` | Stable id. Never reuse or renumber ids; the page numbers shots for display only. |
| `label` | Short human name shown on the page and in messages ("The courtyard"). |
| `file` | Absolute path to the original clip or photo in the workspace. |
| `in` | Start time in the source, in seconds (ignored for photos). |
| `beats` | Length on screen: 0.5, 1, 1.5, 2, 3, 4, 6 or 8. |
| `speed` | 0.5–2. Below 1 is slow motion. If the source fps × speed is under 30, frames are motion-interpolated (smooth, slower to render). Photos ignore speed. |
| `motion` | `push-in` (default, 4%), `push-out`, `static`, `pan-left`, `pan-right`. |
| `look` | `calm` (default house grade), `natural` (untouched), `warm`, `cool`, `bw`, `reference` (the reference reel's colour), `brand` (the profile's LUT `.cube`; falls back to `calm` without one), `lut:film-warm`, `lut:teal-orange`, `lut:cafe-mocha`, `lut:bleach` (bundled film LUTs) or `lut:/path/to/file.cube`. |
| `transition` | Into the next shot: `cut` (default), `dissolve`, `flash` (white), `dip` (black), `zoom-blur`, `whip-left`/`whip-right`/`whip-up`/`whip-down` (whip pan: slide + motion blur baked into both shots, joined by a cut), `slide-left`, `slide-right`, `zoom`, `blur`. Transitions start on the beat and last 0.25–0.35 s; `tdur` overrides the length in seconds. |
| `ramp` | Speed ramp instead of a constant `speed`: `slow-mid` (rush in, hang on the moment, rush out), `ramp-in` (fast then slow), `ramp-out` (slow then fast into the cut), `hit` (real time, sudden slow-mo mid-shot), or keys `[[fraction, speed], ...]`, eased between. 60 fps footage gives real frames down to 0.5×; slower is interpolated. A ramped shot's own sound is dropped. |
| `subject` | `bg-blur` (background blurred: fake shallow depth of field) or `color-pop` (subject in colour, rest black and white). The subject (person, cup, jar: whatever stands out) is cut out per frame with Apple Vision. |
| `overlay` | `light-leak` (warm glow sweeps across the last 0.9 s), `flare` (anamorphic lens flare), `steam` (wisps rising from the cup), `snow`, `dust`, `bokeh`. |
| `effect` | Effects copied from the reference (text-reveal, panels, punch-in, tone, match-tone: see fx.py) and the cinematic ones with their own timing (seconds from the shot's start): `{"type": "light-leak", "t", "dur", "color", "strength", "side"}`, `{"type": "flare", "t", "dur", "x", "y", "color"}`, `{"type": "shake", "t", "dur", "amount"}`, `{"type": "particles", "kind": "snow"\|"dust"\|"bokeh", "t", "dur", "density"}`, `{"type": "steam", "x", "y", "w", "strength"}`, `{"type": "text-behind", "text", "y", "size", "color", "font", "t", "dur"}` (big text the subject stands in front of), `{"type": "bg-blur", "amount"}`, `{"type": "color-pop"}`. |
| `fx`, `fy` | Crop focus, 0–1 (0.5 = centre). Use `fx` below 0.5 to keep something on the left of a wide frame in the 9:16 crop. |
| `audio` | `mute` (default) or `original`: keep the clip's own sound (ASMR: grinder, pour), placed exactly on the shot and sped/slowed with it. Photos have none. |
| `info` | What the analysis saw ("pouring · quality 0.91"; "spare" for unkept suggestions). Shown on the page; not used to render. |
| `note` | Free text from the user ("start later", "crop left"); act on it, then clear it. |
| `keep` | `false` = out of the reel but still on the page. |

## Length and timing
Total length ≈ sum of `beats` of kept shots × `beat`. Each shot starts and ends on beat timestamps (`beat_times`, or multiples of `beat`), rounded to 30 fps frames from a running total, so rounding never drifts. A shot followed by a transition is rendered a few frames longer (its tail), and the next shot fades in from the beat.

## Editing by numbers
When the user says "shot 8", count kept shots in file order: the 8th kept shot. Confirm by label in your reply ("Menu flip, Santa stocking and Letter detail are now slow") because numbers move after removals.
