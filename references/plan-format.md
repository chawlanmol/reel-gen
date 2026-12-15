# plan.json

One file describes the whole reel. The storyboard page reads it and gives it back (Copy plan), and `render.py` / `assemble.py` render exactly what it says. Shot order in the file is the reel's order; shots with `"keep": false` stay in the file (so they can be added back) but aren't rendered.

```json
{
  "project": "Belaku Christmas",
  "beat": 0.857,
  "fps": 30,
  "title": {"line1": "BELAKU COFFEE, JAYANAGAR", "line2": "light, coffee and Christmas", "pos": "top"},
  "shots": [
    {"id": "s1", "label": "The order", "file": "/abs/path/IMG_7905.MOV", "in": 5.15,
     "beats": 2, "speed": 0.8, "motion": "push-in", "look": "calm", "transition": "cut", "keep": true,
     "note": ""},
    {"id": "s2", "label": "Photo moment", "file": "/abs/path/IMG_7919.jpg", "in": 0,
     "beats": 2, "motion": "push-in", "look": "calm", "transition": "dissolve", "keep": true, "fx": 0.24}
  ]
}
```

| Field | Meaning |
|---|---|
| `beat` | Seconds per beat of the song. Every shot lasts a whole number of half-beats, so cuts land on the beat. |
| `title.pos` | `top` or `bottom`. Leave both lines empty for no title. |
| `id` | Stable id. Never reuse or renumber ids; the page numbers shots for display only. |
| `label` | Short human name shown on the page and in messages ("The courtyard"). |
| `file` | Absolute path to the original clip or photo in the workspace. |
| `in` | Start time in the source, in seconds (ignored for photos). |
| `beats` | Length on screen: 0.5, 1, 1.5, 2, 3 or 4. |
| `speed` | 0.5–2. Below 1 is slow motion. If the source fps × speed is under 30, frames are motion-interpolated (smooth, slower to render). Photos ignore speed. |
| `motion` | `push-in` (default, 4%), `push-out`, `static`, `pan-left`, `pan-right`. |
| `look` | `calm` (default house grade), `natural` (untouched), `warm`, `cool`, `bw`. |
| `transition` | Into the next shot: `cut` (default), `dissolve`, `flash` (white), `dip` (black), `slide-left`, `slide-right`, `zoom`, `blur`. Transitions start on the beat and last 0.25–0.35 s; `tdur` overrides the length in seconds. |
| `fx`, `fy` | Crop focus, 0–1 (0.5 = centre). Use `fx` below 0.5 to keep something on the left of a wide frame in the 9:16 crop. |
| `note` | Free text from the user ("start later", "crop left"); act on it, then clear it. |
| `keep` | `false` = out of the reel but still on the page. |

## Length and timing
Total length = sum of `beats` of kept shots × `beat`. Each shot's frame count is taken from a running beat grid at 30 fps, so rounding never drifts. A shot followed by a transition is rendered a few frames longer (its tail), and the next shot fades in from the beat.

## Editing by numbers
When the user says "shot 8", count kept shots in file order: the 8th kept shot. Confirm by label in your reply ("Menu flip, Santa stocking and Letter detail are now slow") because numbers move after removals.
