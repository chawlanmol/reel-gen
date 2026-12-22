#!/usr/bin/env python3
"""Read a reference reel automatically: its song's beats and its edit.

From the reel's own audio (librosa): tempo, every beat timestamp, energy per beat and drops
(sudden jumps in energy). From its picture (PySceneDetect): every cut, each shot's length in beats,
a frame per shot and, with a brand profile, what each shot shows (OpenCLIP, the profile's categories).

SOURCE can be a reel link (Instagram, TikTok, YouTube; downloaded with yt-dlp), a video file
(e.g. a screen recording of the reel) or just a song file (beats only).

usage: reference.py SOURCE --work WORK [--profile brand-profile.json] [--cookies-from-browser chrome]
writes WORK/reference.json, WORK/reference_audio.m4a and WORK/reference_sheet.jpg (look at it)
"""
import argparse, glob, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from common import run, save, load, probe, has_audio

AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg")

def fetch(src, work, cookies=None):
    """A link is downloaded with yt-dlp; a local file is used as is."""
    if os.path.exists(src): return os.path.abspath(src)
    import yt_dlp
    opts = {"outtmpl": os.path.join(work, "reference.%(ext)s"), "format": "bv*+ba/b", "merge_output_format": "mp4",
            "quiet": True, "no_warnings": True, "overwrites": True}
    if cookies: opts["cookiesfrombrowser"] = (cookies,)
    try:
        with yt_dlp.YoutubeDL(opts) as y: y.download([src])
    except Exception as e:
        sys.exit(f"Couldn't download the reel ({str(e).splitlines()[0][:200]}).\n"
                 "Try --cookies-from-browser chrome (logged in to Instagram), or use a screen recording of the reel.")
    got = [p for p in glob.glob(os.path.join(work, "reference.*")) if not p.endswith((".json", ".jpg", ".m4a", ".wav"))]
    if not got: sys.exit("Download produced no file.")
    return got[0]

def beats(audio):
    """Tempo, beat times, energy per beat (0-1) and drops, from the audio itself."""
    import librosa, tempfile
    with tempfile.TemporaryDirectory() as tmp:                 # soundfile can't read m4a: decode with ffmpeg
        wav = os.path.join(tmp, "a.wav")
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", audio, "-ac", "1", "-ar", "22050", wav])
        y, sr = librosa.load(wav, sr=22050, mono=True)
    hop = 512
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo, frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop)
    tempo = float(np.atleast_1d(tempo)[0])
    bt = librosa.frames_to_time(frames, sr=sr, hop_length=hop)
    if len(bt) < 4:
        return dict(tempo=tempo, beat=60 / tempo if tempo else 0.5, beat_times=[round(float(t), 3) for t in bt],
                    energy=[], drops=[], duration=len(y) / sr)
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    edges = list(frames) + [len(rms)]
    e = np.array([rms[edges[i]:max(edges[i] + 1, edges[i + 1])].mean() for i in range(len(frames))])
    e = (e - e.min()) / max(1e-9, e.max() - e.min())
    e = np.convolve(e, np.ones(2) / 2, mode="same")             # smooth over two beats
    drops, last = [], -99
    for i in range(4, len(e)):
        before = e[max(0, i - 8):i].mean()
        if e[i] > 0.55 and e[i] - before > 0.25 and i - last >= 8:
            drops.append(i); last = i
    # every sound hit (ticks, clicks, snaps), finer than beats: effects that step on them sync to these
    ons = librosa.onset.onset_detect(y=y, sr=sr, hop_length=128, units="time", backtrack=False)
    return dict(tempo=round(tempo, 1), beat=round(float(np.median(np.diff(bt))), 4),
                beat_times=[round(float(t), 3) for t in bt], energy=[round(float(v), 3) for v in e],
                drops=drops, duration=round(len(y) / sr, 3), onsets=[round(float(t), 3) for t in ons])

def frames(video, fps, w, h, vf_extra=""):
    """Decode a video to small RGB frames (numpy, N x h x w x 3)."""
    import subprocess
    vf = f"fps={fps},scale={w}:{h}" + (f",{vf_extra}" if vf_extra else "")
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-vf", vf, "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)

def cuts(video, dur, beat_times=(), extra=()):
    """Shot boundaries in seconds. Hard cuts AND dissolves: each frame is compared with the one
    0.27 s before, and a cut is a clear peak over the local level. Cuts near a beat snap to it."""
    import cv2
    fps, lag = 15, 4
    f = frames(video, fps, 72, 128)
    if len(f) < lag * 3: return [(0.0, dur)]
    lab = np.stack([cv2.cvtColor(x, cv2.COLOR_RGB2LAB).astype(np.float32) for x in f])
    d = np.zeros(len(lab))
    d[lag:] = np.abs(lab[lag:] - lab[:-lag]).mean(axis=(1, 2, 3))
    found, r = [], int(1.5 * fps)
    for i in range(lag, len(d)):
        win = d[max(lag, i - r):i + r + 1]
        if d[i] < max(6.0, 2.0 * np.percentile(win, 30)) or d[i] < d[max(lag, i - 6):i + 7].max(): continue
        t = (i - lag / 2) / fps                      # middle of the change
        if not found or t - found[-1] > 0.4: found.append(t)
    # hard cuts frame to frame at 30 fps: catches fast montages (a cut every 0.1-0.3 s) the lag test merges
    f30 = frames(video, 30, 72, 128)
    hs = [cv2.calcHist([x], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel() for x in f30]
    hs = [h / max(1, h.sum()) for h in hs]
    import style
    gs = [cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in f30]
    def same_picture(i):         # a light/tone change keeps the picture's edges; a cut doesn't
        a, b = gs[i - 1], gs[i]
        return a.std() > 2 and b.std() > 2 and style.same_structure(a, b) > 0.6
    # same-colour cuts (same backdrop, only the subject changes) barely move the histogram: a one-frame spike in
    # pixel difference, far over the shot's own motion, that also changes the picture's structure is a cut too,
    # unless the picture comes back to an earlier state (a sign blinking, lights flickering: not a cut)
    gd = np.zeros(len(gs))
    gd[1:] = [np.abs(gs[i].astype(np.float32) - gs[i - 1]).mean() for i in range(1, len(gs))]
    def comes_back(i):
        a, b = gs[i - 1].astype(np.float32), gs[i].astype(np.float32)
        near = lambda x, y: np.abs(gs[x].astype(np.float32) - y).mean()
        return (min((near(j, b) for j in range(max(0, i - 20), i - 1)), default=1e9) < 0.35 * gd[i] or
                min((near(k, a) for k in range(i + 1, min(len(gs), i + 21))), default=1e9) < 0.35 * gd[i])
    def spike(i):
        w = gd[max(1, i - 15):i + 16]
        return gd[i] > max(12.0, 6 * np.median(w)) and gd[i] >= gd[max(1, i - 3):i + 4].max() and not comes_back(i)
    hard = [i / 30 for i in range(1, len(hs))
            if (0.5 * np.abs(hs[i] - hs[i - 1]).sum() > 0.3 or spike(i)) and not same_picture(i)]
    # a slower (dissolve) detection near an exact frame cut is that cut; one where the picture didn't change is a light change
    soft = [t for t in found if all(abs(t - h) > 0.2 for h in hard)
            and not same_picture(min(len(gs) - 1, max(1, int(round(t * 30)))))]
    # cuts added by hand after reading the strips (a jump cut inside a locked-off shot, a cut hidden by fast motion)
    found = sorted(hard + soft + [float(t) for t in extra if all(abs(float(t) - h) > 0.1 for h in hard + soft)])
    found = [t for k, t in enumerate(found) if k == 0 or t - found[k - 1] > 0.08]
    bt = np.array(beat_times or [])
    if len(bt):
        found = [float(bt[np.abs(bt - t).argmin()]) if np.abs(bt - t).min() < 0.034 else t for t in found]
    edges = sorted({0.0, *[round(t, 3) for t in found if 0.08 < t < dur - 0.08], round(dur, 3)})
    return [(a, b) for a, b in zip(edges, edges[1:]) if b - a > 0.06]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source"); ap.add_argument("--work", required=True)
    ap.add_argument("--profile"); ap.add_argument("--cookies-from-browser", dest="cookies")
    ap.add_argument("--cuts", default="", help="extra cut times in seconds, comma separated (cuts the reader "
                    "missed: jump cuts in a locked-off shot); they get the same style reading as found ones")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    src = fetch(a.source, a.work, a.cookies)
    is_audio = src.lower().endswith(AUDIO_EXT)
    ref = {"source": a.source, "file": src, "version": 2}

    if is_audio or has_audio(src):
        audio = os.path.join(a.work, "reference_audio.m4a")
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-vn", "-c:a", "aac", "-b:a", "192k", audio])
        ref["audio"] = audio
        ref.update(beats(audio))
        print(f"song: {ref['tempo']} BPM, beat {ref['beat']}s, {len(ref['beat_times'])} beats, "
              f"drops at beats {ref['drops'] or 'none'}")
    else:
        print("this reel has no sound: no beats (add the song file with a second run, or set beat by hand)")

    if not is_audio:
        info = probe(src)
        ref["duration"] = round(info["duration"], 3)
        beat = ref.get("beat") or 0.5
        shots = []
        bt = ref.get("beat_times") or []
        def pos_exact(t):
            if len(bt) < 2: return t / beat
            if t <= bt[0]: return (t - bt[0]) / beat
            if t >= bt[-1]: return len(bt) - 1 + (t - bt[-1]) / beat
            return float(np.interp(t, bt, np.arange(len(bt))))
        def pos(t):
            """Where time t falls in the song, in beats (quarter-beat steps), counted on the real beat times."""
            if len(bt) < 2: return round(t / beat * 4) / 4
            if t <= bt[0]: x = (t - bt[0]) / beat
            elif t >= bt[-1]: x = len(bt) - 1 + (t - bt[-1]) / beat
            else: x = float(np.interp(t, bt, np.arange(len(bt))))
            return round(x * 4) / 4
        extra = [float(x) for x in a.cuts.split(",") if x.strip()]
        if extra: ref["cuts_added"] = extra
        for i, (t0, t1) in enumerate(cuts(src, info["duration"], bt, extra)):
            frame = os.path.join(a.work, "ref_frames", f"r{i + 1}.jpg")
            os.makedirs(os.path.dirname(frame), exist_ok=True)
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{(t0 + t1) / 2:.3f}", "-i", src, "-frames:v", "1",
                 "-vf", "scale=-2:640", "-q:v", "3", frame])
            shots.append(dict(n=i + 1, start=t0, end=t1, seconds=round(t1 - t0, 2),
                              at_beat=max(0.0, pos(t0)), frame=frame))
        # each shot's length = beats between its cut and the next, so holds and half-beat cuts are kept
        # exactly and the reel never drifts off the reference's cut points
        ends = [s["at_beat"] for s in shots[1:]] + [pos(info["duration"])]
        for s, e in zip(shots, ends): s["beats"] = max(0.25, e - s["at_beat"])
        # exact lengths too (in beats, unrounded): a plan built from these cuts on the reference's very frames
        ex = [max(0.0, pos_exact(s["start"])) for s in shots] + [pos_exact(info["duration"])]
        for s, a_, b_ in zip(shots, ex, ex[1:]): s["beats_exact"] = round(max(0.05, b_ - a_), 4)
        cats = (load(a.profile).get("categories") if a.profile else None) or {}
        if cats and shots:
            import vision
            from PIL import Image
            ok = [s for s in shots if os.path.exists(s["frame"])]
            for s, p in zip(ok, vision.classify(vision.embed_images([Image.open(s["frame"]) for s in ok]), cats)):
                s["category"] = next(iter(p)); s["confidence"] = p[s["category"]]
                s["probs"] = dict(list(p.items())[:3])   # top-3: prob-weighted matching, not hard labels
        ref["shots"] = shots
        # the reference's STYLE: grade, transitions, camera moves, in-shot effects, overlay text
        import style
        ref.update(style.analyse(src, shots, a.work, ref.get("onsets") or []))
        describe(ref)
        lens = [s["seconds"] for s in shots]
        print(f"edit: {len(shots)} shots in {ref['duration']:.1f}s, average {np.mean(lens):.2f}s "
              f"({np.mean([s['beats'] for s in shots]):.1f} beats)")
        sheet(shots, os.path.join(a.work, "reference_sheet.jpg"))
    save(ref, os.path.join(a.work, "reference.json"))
    print("wrote", os.path.join(a.work, "reference.json"))

def beat_pos(ref, t):
    """'b12' on a beat, 'b12+1/2' on the half, 'b12+1/4' on a quarter, else the nearest beat with an offset"""
    bt = ref.get("beat_times") or []
    if len(bt) < 2: return "?"
    x = float(np.interp(t, bt, np.arange(len(bt)), left=(t - bt[0]) / ref["beat"], right=len(bt) - 1 + (t - bt[-1]) / ref["beat"]))
    q = round(x * 4) / 4
    if abs(x - q) * ref["beat"] > 0.045: return f"b{x:.2f}"
    whole, frac = int(q // 1), q % 1
    return f"b{whole}" + {0: "", 0.25: "+1/4", 0.5: "+1/2", 0.75: "+3/4"}[frac]

def describe(ref):
    g = ref.get("grade") or {}
    if g: print(f"look: brightness {g['brightness']:.2f}, contrast {g['contrast']:.2f}, saturation {g['saturation']:.2f}, "
                f"warmth {g['warmth']:+.2f}")
    for s in ref["shots"]:
        bits = [s.get("transition_in", "cut") + (f" {s['tdur_in']}s" if s.get("tdur_in") else ""),
                s.get("motion", "static") + (f" {s['motion_amount']:g}" if s.get("motion_amount") else "")]
        for e in s.get("effects") or []:
            on = lambda ts: ", ".join(f"{t:.2f}s={beat_pos(ref, t)}" for t in ts)
            if e["type"] == "text-reveal":
                bits.append(f"text reveal {' / '.join(repr(l['text']) for l in e['lines'])} in {len(e['ticks'])} steps"
                            + (f", dark from {e['dark_from']}s" if e.get("dark_from") else "") + f" [{on(e['ticks'])}]")
            elif e["type"] == "panels":
                bits.append(f"{len(e['boxes'])} {e['orientation']} panels pop on black [{on(e['ticks'])}], fill at {e['fill']}s")
            elif e["type"] in ("punch-in", "punch-out", "tone"):
                tj = e.get("tone")
                bits.append(f"{e['type']}" + (f" x{e['zoom']}" if e.get("zoom") else "") + f" at {on([e['t']])}"
                            + (f" (tone: brightness x{tj['brightness']}, saturation x{tj['saturation']}, warmth {tj['warmth']:+})" if tj else ""))
        mc = s.get("match_cut")
        if mc:
            tj = mc.get("tone")
            bits.insert(1, "match cut (same place" + (f", zoom x{mc['zoom']}" if abs(mc['zoom'] - 1) > 0.04 else "")
                        + (f", tone: brightness x{tj['brightness']}, saturation x{tj['saturation']}, warmth {tj['warmth']:+}" if tj else "") + ")")
        print(f"  shot {s['n']:>2} @{s['start']:.2f}s={beat_pos(ref, s['start'])}  " + " · ".join(bits))
    for t in ref.get("texts") or []:
        print(f"  overlay text '{t['text']}' {t['start']:.1f}-{t['end']:.1f}s {t['anim']} {t['color']} at {t['box']}")
    if not ref.get("texts"): print("  overlay text: none found")
    print("look at:", ref.get("strips"))

def sheet(shots, out):
    from PIL import Image, ImageDraw
    tw, th, cols = 180, 320, 8
    rows = (len(shots) + cols - 1) // cols
    im = Image.new("RGB", (cols * (tw + 8) + 8, rows * (th + 44) + 8), (22, 22, 22)); d = ImageDraw.Draw(im)
    for i, s in enumerate(shots):
        x, y = 8 + (i % cols) * (tw + 8), 8 + (i // cols) * (th + 44)
        d.text((x, y), f"{s['n']}  {s['start']:.2f}s  {s['beats']:g} beats", fill=(255, 215, 150))
        d.text((x, y + 14), s.get("category", "")[:26], fill=(200, 200, 200))
        if os.path.exists(s["frame"]):
            f = Image.open(s["frame"]); f.thumbnail((tw, th)); im.paste(f, (x, y + 32))
    im.save(out, quality=85); print("sheet", out)

if __name__ == "__main__":
    main()
