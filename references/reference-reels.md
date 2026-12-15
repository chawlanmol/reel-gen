# Reading a reference reel

Normally `scripts/reference.py` does this automatically (download, beats, cuts, shot content). Use this page when the download is refused and there's no screen recording, or to check details the script can't see: on-screen text, its font and position, and colour.

Instagram pages can't be fetched (WebFetch is refused), so read the reel in Claude in Chrome. If no Chrome is connected, ask for a screen recording or a few screenshots instead.

## Stepping through the video
1. Open the post (`/p/<code>/` or `/reel/<code>/`), take one screenshot to find where the video sits on screen (the JS rect is in CSS pixels and can differ from screenshot coordinates).
2. Read its length and pause it:
   ```js
   const v=document.querySelector('video'); v.pause(); v.muted=true; JSON.stringify({dur:v.duration,w:v.videoWidth,h:v.videoHeight})
   ```
3. Seek and capture in one browser batch: for each time `t`,
   ```js
   const v=document.querySelector('video'); await new Promise(r=>{v.onseeked=()=>r(); v.currentTime=t;}); v.currentTime
   ```
   followed by a `zoom` screenshot of the video region at a small scale (0.3–0.5). Sample every ~1 s first, then every 0.15–0.25 s around a change to see whether it's a hard cut or a transition (blur, white flash, slide, zoom).
4. `get_page_text` gives the caption; the audio link (`/reels/audio/…`) text reads "Artist • Song".

## What to note (this is the brief)
- Length and number of shots; average shot length; which shots are held ~2× longer.
- Transitions: hard cuts on the beat are the most common; note any flash, whip/slide, zoom or dissolve and where.
- Movement inside shots: slow push-ins, handheld drifts, pans, slow motion.
- Shot types and their rhythm: exterior/sign → drink close-up → decor detail → hand holding the cup → person at the photo spot → pour → wide.
- On-screen text: exact structure (e.g. "PLACE, AREA" in bold caps + a script tagline), position, whether it stays the whole time.
- Colour: warm night, bright day, film-like, etc.

## The song
- Name from the audio link; tempo from a quick search ("<song> BPM"). Slow 6/8 ballads are often listed around 70 BPM: one cut per dotted-quarter pulse, about 0.86 s, feels right.
- If the trend uses a sped-up version, the beat is shorter; ask the user, or time a few cuts in the trend reel.
- The song is not put in the file (see SKILL.md, step 8).
