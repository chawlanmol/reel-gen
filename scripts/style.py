"""Read a reference reel's STYLE, not just its rhythm, so the draft copies it first and the brand is
layered on top only when asked.

  grade        the reel's colour: per-channel mean/std (RGB), brightness, contrast, saturation, warmth
  per shot     the transition INTO it (cut / dissolve / flash / dip, with its length) and the camera move
               (static / push-in / push-out / pan, and how much)
  effects      text that lights up or types on letter by letter (a sign switching on, a caption typing in),
               with the moment it goes dark, the visual steps and the song's ticks it lands on
  texts        overlay text (on the screen, not in the scene): words, place, size, colour, timing, animation
  strips       reference_strips.jpg: each shot's first 1.6 s at 10 fps, one row per shot. LOOK at it:
               anything here that the plan doesn't reproduce is a miss.

Called by reference.py; analyse() returns a dict merged into reference.json.
"""
import os, subprocess
import numpy as np

FPS = 30

def frames(video, fps, w, h):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-vf", f"fps={fps},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)

# ---------- colour ----------
def grade(fr):
    import cv2
    x = fr[::3].reshape(-1, 3).astype(np.float32)
    hsv = cv2.cvtColor(fr[::3].reshape(-1, fr.shape[2], 3), cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
    luma = x @ np.array([0.299, 0.587, 0.114], np.float32)
    return dict(mean=[round(float(v), 2) for v in x.mean(0)], std=[round(float(v), 2) for v in x.std(0)],
                brightness=round(float(luma.mean()) / 255, 3), contrast=round(float(luma.std()) / 255, 3),
                saturation=round(float(hsv[:, 1].mean()) / 255, 3),
                warmth=round(float(x[:, 0].mean() - x[:, 2].mean()) / 255, 3),
                black=round(float(np.percentile(luma, 2)) / 255, 3), white=round(float(np.percentile(luma, 98)) / 255, 3))

# ---------- transitions ----------
def transition_into(Lm, d, t, sharp=None):
    """What joins the previous shot to the one starting at t (seconds)."""
    c = int(round(t * FPS)); n = len(Lm)
    if c <= 2 or c >= n - 2: return "cut", 0
    if sharp is not None:
        # zoom/whip blur: the picture smears out over the last frames before the cut and sharpens after
        ref_s = np.median(sharp[max(0, c - 20):max(1, c - 8)])
        pre = sharp[max(0, c - 4):c]
        post = sharp[c:min(n, c + 4)]
        if ref_s > 0 and len(pre) and pre.min() < 0.3 * ref_s and post.min() < 0.6 * np.median(sharp[min(n - 1, c + 8):min(n, c + 20)] if c + 9 < n else [ref_s]):
            k = int((sharp[max(0, c - 8):c] < 0.6 * ref_s).sum())
            return "zoom-blur", round(min(0.5, max(0.1, 2 * k / FPS)), 2)
    w = slice(max(0, c - 10), min(n, c + 11))
    around = np.concatenate([Lm[max(0, c - 18):max(0, c - 9)], Lm[min(n, c + 9):min(n, c + 18)]])
    base = float(np.median(around)) if len(around) else float(Lm[w].mean())
    peak, trough = float(Lm[w].max()), float(Lm[w].min())
    if peak > 200 and peak - base > 50:
        k = int((Lm[w] > base + 0.5 * (peak - base)).sum())
        return "flash", round(min(0.6, max(0.1, k / FPS)), 2)
    if trough < 20 and base > 45:
        k = int((Lm[w] < base * 0.4).sum())
        return "dip", round(min(0.8, max(0.15, k / FPS)), 2)
    j = max(range(max(1, c - 2), min(n, c + 3)), key=lambda k: d[k])
    if d[j] > 0 and d[j] >= 0.6 * d[w].max() and d[j] > 3 * np.median(d[w]):
        return "cut", 0                                       # one big single-frame jump: a hard cut
    dw = d[w]
    if dw.max() > 0:
        active = int((dw > 0.25 * dw.max()).sum())
        if active >= 5 and dw.max() / dw.sum() < 0.35:
            return "dissolve", round(min(1.0, active / FPS), 2)
    return "cut", 0

# ---------- camera move ----------
def relate(a, b, min_inliers=25):
    """Are two grey frames the same place? -> (zoom, x shift) if so, else None."""
    import cv2
    a, b = np.ascontiguousarray(a, np.uint8), np.ascontiguousarray(b, np.uint8)
    orb = cv2.ORB_create(1000)
    k1, d1 = orb.detectAndCompute(a, None); k2, d2 = orb.detectAndCompute(b, None)
    if d1 is None or d2 is None or len(k1) < 20 or len(k2) < 20: return None
    m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(m) < min_inliers: return None
    p1 = np.float32([k1[x.queryIdx].pt for x in m]); p2 = np.float32([k2[x.trainIdx].pt for x in m])
    M, inl = cv2.estimateAffinePartial2D(p1, p2, method=cv2.RANSAC, ransacReprojThreshold=3)
    if M is None or inl is None or inl.sum() < min_inliers: return None
    s = float(np.hypot(M[0, 0], M[1, 0]))
    cx = a.shape[1] / 2
    return s, float((M[0, 0] * cx + M[0, 1] * a.shape[0] / 2 + M[0, 2] - cx) / a.shape[1])

def look_of(f):
    import cv2
    x = f.reshape(-1, 3).astype(np.float32)
    hsv = cv2.cvtColor(f, cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
    return x.mean() / 255, hsv[:, 1].mean() / 255, (x[:, 0].mean() - x[:, 2].mean()) / 255

def tone_jump(fa, fb):
    """dict(brightness x, saturation x, warmth +) if the look jumps, else None"""
    (b0, s0, w0), (b1, s1, w1) = look_of(fa), look_of(fb)
    if abs(b1 - b0) > 0.06 or abs(s1 - s0) > 0.08 or abs(w1 - w0) > 0.05:
        return dict(brightness=round(float(b1 / max(0.02, b0)), 3), saturation=round(float(s1 / max(0.02, s0)), 3),
                    warmth=round(float(w1 - w0), 3))
    return None

def camera_move(a, b):
    """Similarity transform between two grey frames -> (zoom factor, x shift as a fraction of width)."""
    import cv2
    orb = cv2.ORB_create(800)
    k1, d1 = orb.detectAndCompute(a, None); k2, d2 = orb.detectAndCompute(b, None)
    if d1 is None or d2 is None or len(k1) < 12 or len(k2) < 12: return 1.0, 0.0
    m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(m) < 12: return 1.0, 0.0
    p1 = np.float32([k1[x.queryIdx].pt for x in m]); p2 = np.float32([k2[x.trainIdx].pt for x in m])
    M, inl = cv2.estimateAffinePartial2D(p1, p2, method=cv2.RANSAC, ransacReprojThreshold=3)
    if M is None or inl is None or inl.sum() < 10: return 1.0, 0.0
    s = float(np.hypot(M[0, 0], M[1, 0]))
    cx = a.shape[1] / 2
    tx = (M[0, 0] * cx + M[0, 1] * a.shape[0] / 2 + M[0, 2] - cx) / a.shape[1]   # how far the centre moved
    return s, float(tx)

def motion_name(s, tx):
    if s > 1.025: return "push-in", round(min(0.25, s - 1), 3)
    if s < 0.975: return "push-out", round(min(0.25, 1 / s - 1), 3)
    if abs(tx) > 0.05: return ("pan-right" if tx < 0 else "pan-left"), round(min(0.2, abs(tx)), 3)
    return "static", 0

# ---------- text ----------
def _vov(a, b):
    """vertical overlap of two boxes, as a share of the smaller height"""
    top, bot = max(a[1], b[1]), min(a[1] + a[3], b[1] + b[3])
    return max(0.0, bot - top) / max(1e-6, min(a[3], b[3]))

def _hov(a, b):
    return min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > -0.02

def text_tracks(video, dur, fps=10):
    """OCR every 0.1 s and link what's read into tracks: the same text place over time."""
    import ocr
    if not ocr.AVAILABLE: return []
    fr = frames(video, fps, 540, 960)
    tracks = []
    for i, f in enumerate(fr):
        t = round(i / fps, 3)
        for o in ocr.ocr(f, min_h=0.015):
            if len(ocr.letters(o["text"])) < 1: continue
            best = None
            for tr in tracks:
                lt, _, lb = tr[-1]
                if 0 < t - lt <= 1.5 / fps + 1e-6 and _vov(lb, o["box"]) > 0.5 and _hov(lb, o["box"]):
                    best = tr; break
            (best.append((t, o["text"], o["box"])) if best else tracks.append([(t, o["text"], o["box"])]))
    return [tr for tr in tracks if len(tr) >= 3 or len(ocr.letters(tr[-1][1])) >= 4]

def text_colour(video, t, box, span=None):
    """Colour of the letters in box. With span (start, end) of a caption that stays over a changing picture,
    the letters are the pixels that don't change between frames across it (shadows and outlines are thin)."""
    import cv2
    if span and span[1] - span[0] > 1.0:
        fs = [frames_at(video, span[0] + (span[1] - span[0]) * q, 540, 960) for q in (0.3, 0.5, 0.7, 0.9)]
        fs = [f for f in fs if f is not None]
        if len(fs) >= 3:
            h, w = fs[0].shape[:2]
            x0, y0 = int(box[0] * w), int(box[1] * h); x1, y1 = int((box[0] + box[2]) * w), int((box[1] + box[3]) * h)
            st = np.stack([f[max(0, y0):y1, max(0, x0):x1].astype(np.float32) for f in fs])
            still = st.std(0).mean(-1) < 10
            if still.size and still.mean() > 0.04:
                px = st.mean(0)[still]
                lum = px.mean(1)
                top = px[lum >= np.percentile(lum, 50)] if np.ptp(lum) > 60 else px    # letters vs their shadow
                return "#%02X%02X%02X" % tuple(int(v) for v in np.median(top, axis=0))
    f = frames_at(video, t, 540, 960)
    if f is None: return "#FFFFFF"
    h, w = f.shape[:2]
    x0, y0 = int(box[0] * w), int(box[1] * h); x1, y1 = int((box[0] + box[2]) * w), int((box[1] + box[3]) * h)
    reg = f[max(0, y0):y1, max(0, x0):x1]
    if reg.size == 0: return "#FFFFFF"
    g = cv2.cvtColor(reg, cv2.COLOR_RGB2GRAY)
    _, th = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    cls = th > 0 if (th > 0).sum() < (th == 0).sum() else th == 0      # text = the smaller class
    c = np.median(reg[cls], axis=0) if cls.any() else np.array([255, 255, 255])
    return "#%02X%02X%02X" % tuple(int(v) for v in c)

def frames_at(video, t, w, h):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1",
                          "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3) if len(raw) == w * h * 3 else None

def visual_steps(fr30, box, t0, t1):
    """Exact frames where the text area jumps in brightness (each letter switching on), between t0 and t1."""
    h, w = fr30.shape[1:3]
    x0, y0 = int(box[0] * w), int(box[1] * h); x1, y1 = int((box[0] + box[2]) * w) + 1, int((box[1] + box[3]) * h) + 1
    a, b = max(0, int(t0 * FPS) - 2), min(len(fr30), int(t1 * FPS) + 3)
    reg = fr30[a:b, y0:y1, x0:x1].astype(np.float32).mean(axis=(1, 2, 3))
    d = np.abs(np.diff(reg))
    if not len(d): return []
    thr = max(1.5, 4 * float(np.median(d)))
    return [round((a + i + 1) / FPS, 3) for i in range(len(d))
            if d[i] > thr and d[i] >= d[max(0, i - 1):i + 2].max()]

def lights_up(fr30, box, t0, t1, rise=10.0):
    """Does the text area get clearly brighter from just before the text appears to when it is fully read?
    A sign lighting up does; printed lettering turning or sliding into view mostly doesn't."""
    h, w = fr30.shape[1:3]
    x0, y0 = int(box[0] * w), int(box[1] * h); x1, y1 = int((box[0] + box[2]) * w) + 1, int((box[1] + box[3]) * h) + 1
    def lum(t):
        i = min(len(fr30) - 1, max(0, int(round(t * FPS))))
        return float(fr30[i, y0:y1, x0:x1].astype(np.float32).mean())
    a, b = lum(max(0.0, t0 - 0.15)), lum(t1)
    # from dark: a carton sliding in over a grey wall rose 76 -> 119 (0.64), a sign switching on starts far lower
    return b - a >= rise and a <= 0.55 * b

def analyse_text(video, fr30, shots, motions, onsets, dur):
    """-> (effects per shot number, overlay texts)"""
    import ocr
    tracks = text_tracks(video, dur)
    def shot_of(t): return next((s for s in shots if s["start"] - 1e-6 <= t < s["end"]), shots[-1])
    effects, texts = {}, []
    used = set()
    def dedupe(ts):
        out = []
        for t in ts:
            if not any(_vov(t["box"], o["box"]) > 0.6 and abs(t["start"] - o["start"]) < 0.3 for o in out): out.append(t)
        return out
    for k, tr in enumerate(tracks):
        n = [len(ocr.letters(x[1])) for x in tr]
        final = max(tr, key=lambda x: len(ocr.letters(x[1])))
        sh = shot_of(tr[0][0])
        span_cut = shot_of(tr[-1][0])["n"] != sh["n"]
        moved = np.ptp([x[2][1] for x in tr]) if len(tr) > 1 else 0
        mv = motions.get(sh["n"], (1.0, 0.0))
        cam = abs(mv[0] - 1) + abs(mv[1])
        overlay = span_cut and moved < 0.01 or (cam > 0.03 and moved < 0.006)
        grows = sum(1 for a, b in zip(n, n[1:]) if b > a) >= 2 and min(n[:max(1, len(n) // 3)]) <= max(n) // 2
        if grows:
            t_full = next(x[0] for x in tr if len(ocr.letters(x[1])) == max(n))
            steps = [t for t in visual_steps(fr30, final[2], tr[0][0] - 0.15, t_full + 0.1) if t < sh["end"] - 0.02]
            # lit before the reveal? (the same text, read fully, just before it went dark)
            prev = [p for j, p in enumerate(tracks) if j != k and p[-1][0] <= tr[0][0] + 0.05 and tr[0][0] - p[-1][0] < 0.6
                    and _vov(p[-1][2], final[2]) > 0.3 and len(ocr.letters(p[-1][1])) >= max(n) - 2]
            lit_until = round(prev[-1][-1][0] + 0.1, 3) if prev else None
            for p in prev: used.add(id(p))
            # a second line that switches on right after (smaller, just below)
            subs = []
            for j, p in enumerate(tracks):
                if j == k or id(p) in used: continue
                pb = max(p, key=lambda x: len(x[1]))[2]
                if final[2][1] + final[2][3] - 0.01 <= pb[1] <= final[2][1] + final[2][3] + 2.5 * final[2][3] \
                        and tr[0][0] <= p[0][0] <= t_full + 0.8:
                    subs.append(dict(text=max(p, key=lambda x: len(x[1]))[1], box=pb, appears=p[0][0]))
                    used.add(id(p))
            last = max([t_full] + [s["appears"] for s in subs])
            if subs: steps += [s for s in visual_steps(fr30, subs[0]["box"], min(x["appears"] for x in subs) - 0.2, last + 0.4)
                               if s > (steps[-1] if steps else 0) and s < sh["end"] - 0.02]
            lo, hi = (steps[0] - 0.08, steps[-1] + 0.15) if steps else (tr[0][0] - 0.1, last + 0.15)
            # copy the reference's own picture timing; the song plays from the same offset, so whatever it was
            # synced to (beat, half beat, a tick) comes along exactly. Onsets only fill in if the picture gave none.
            use = steps if steps else [t for t in onsets if lo <= t <= hi]
            ev = dict(type="text-reveal", overlay=bool(overlay), text=final[1], box=final[2], lines=[dict(text=final[1], box=final[2])] +
                      [dict(text=s["text"], box=s["box"]) for s in subs], dark_from=lit_until if lit_until else None,
                      steps=steps, ticks=[round(t, 3) for t in use], ticks_from="picture" if steps else "song onsets",
                      read=[x[1] for x in tr][:20])
            # a caption typed on over the picture: the same words stay in the same place across the next cut
            # (OCR often reads them as a new track after the cut, so look for that track too)
            later = [p for j, p in enumerate(tracks) if j != k and p[0][0] >= tr[0][0] - 0.1
                     and shot_of(p[-1][0])["n"] != sh["n"] and _vov(max(p, key=lambda x: len(x[1]))[2], final[2]) > 0.4]
            # text that grows and then stays put through a cut is a typed caption, not lettering in the scene
            def held(samples):     # read on both sides of the cut, without a gap, in exactly the same place
                t0 = sh["end"]
                near = [x for x in samples if t0 - 0.35 <= x[0] <= t0 + 0.5]
                if sum(x[0] < t0 for x in near) < 2 or sum(x[0] >= t0 for x in near) < 3: return False
                ts = [x[0] for x in near]
                if max(b - a for a, b in zip(ts, ts[1:])) > 0.25: return False
                # same height and line (OCR box widths jitter with stray letters, so x isn't compared)
                return all(np.ptp([x[2][i] for x in near]) < 0.008 for i in (1, 3)) \
                    and len({"".join(ocr.letters(x[1]))[:8] for x in near}) == 1
            overlay = overlay or (span_cut and held(tr)) or any(held(sorted(tr + p)) for p in later)
            later = later if overlay else []
            for p in later: used.add(id(p))
            if overlay:
                end = max([tr[-1][0]] + [p[-1][0] for p in later]) + 0.1
                texts.append(dict(text=final[1], start=tr[0][0], end=end, box=final[2], anim="type-on",
                                  ticks=ev["ticks"], color=text_colour(video, t_full, final[2], (t_full, end))))
                for sb in subs:
                    texts.append(dict(text=sb["text"], start=sb["appears"], end=end, box=sb["box"], anim="cut",
                                      color=text_colour(video, min(sb["appears"] + 0.2, end - 0.05), sb["box"], (sb["appears"] + 0.3, end))))
            elif lit_until is None and not lights_up(fr30, final[2], tr[0][0], t_full):
                pass    # lettering that only came into view (a carton turned or slid into frame), not lit up from dark
            else:
                effects.setdefault(sh["n"], []).append(ev)
            used.add(id(tr))
    for tr in tracks:
        if id(tr) in used: continue
        final = max(tr, key=lambda x: len(x[1]))
        sh = shot_of(tr[0][0])
        span_cut = shot_of(tr[-1][0])["n"] != sh["n"]
        moved = np.ptp([x[2][0] + x[2][2] / 2 for x in tr]) + np.ptp([x[2][1] for x in tr])
        mv = motions.get(sh["n"], (1.0, 0.0))
        cam = abs(mv[0] - 1) + abs(mv[1])
        if (span_cut or cam > 0.03) and moved < 0.012 and final[2][3] > 0.018 and tr[-1][0] - tr[0][0] >= 0.6:
            texts.append(dict(text=final[1], start=tr[0][0], end=tr[-1][0] + 0.1, box=final[2], anim="cut",
                              color=text_colour(video, (tr[0][0] + tr[-1][0]) / 2, final[2], (tr[0][0], tr[-1][0]))))
    return effects, dedupe(texts)

# ---------- panels (slabs) ----------
def _runs(mask, minlen):
    out, st = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and st is None: st = i
        if not v and st is not None:
            if i - st >= minlen: out.append((st, i))
            st = None
    return out

def windows(f, dark=14, strict=True):
    """Picture windows (slabs) over a blacked-out frame: [(x, y, w, h)] normalised, or None.
    Outside the slabs the frame is black or the same scene darkened almost to black (a faint ghost),
    so slabs are found as bright bands (columns for vertical slabs, rows for horizontal ones), each one's
    full extent measured inside its band, and accepted only if the outside is far darker than the inside."""
    import cv2
    g = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.float32)
    H, W = g.shape
    lit = g > dark
    if lit.mean() > 0.9 or lit.mean() < 0.01: return None
    best = None
    for axis in (0, 1):                               # 0: vertical slabs (split along x); 1: horizontal slabs
        bands = _runs(lit.mean(axis) > 0.12, max(2, (W if axis == 0 else H) // 40))
        out = []
        for a0, a1 in bands:
            sub = g[:, a0:a1] if axis == 0 else g[a0:a1, :]
            prof = (sub > 3).mean(1 if axis == 0 else 0) > 0.3
            idx = np.nonzero(prof)[0]
            if not len(idx): continue
            b0, b1 = idx[0], idx[-1] + 1
            out.append((a0 / W, b0 / H, (a1 - a0) / W, (b1 - b0) / H) if axis == 0 else (b0 / W, a0 / H, (b1 - b0) / W, (a1 - a0) / H))
        if not out: continue
        inside = np.zeros((H, W), bool)
        for x, y, w, h in out: inside[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)] = True
        if inside.mean() > 0.85 or inside.mean() < 0.02: continue
        gi, go = g[inside].mean(), g[~inside].mean()
        if go > 12 or go > 0.25 * gi: continue
        # slabs are framed rectangles: both long sides are sharp edges (bright just inside, dark just outside)
        # and both short ends stop inside the picture (a lit storefront running edge to edge isn't a slab)
        def slab(b):
            x0, y0 = int(b[0] * W), int(b[1] * H); x1, y1 = int((b[0] + b[2]) * W) - 1, int((b[1] + b[3]) * H) - 1
            def edge(a, o): return len(a) > 0 and ((o < 10) & (a > o + 1)).mean() > 0.7
            if b[3] >= b[2] * W / H:       # tall: left/right are the long sides
                if x0 < 3 or x1 > W - 4 or y0 < 3 or y1 > H - 4: return False
                return edge(g[y0:y1, x0 + 1], g[y0:y1, x0 - 2]) and edge(g[y0:y1, x1 - 1], g[y0:y1, x1 + 2])
            if x0 < 3 or x1 > W - 4 or y0 < 3 or y1 > H - 4: return False
            return edge(g[y0 + 1, x0:x1], g[y0 - 2, x0:x1]) and edge(g[y1 - 1, x0:x1], g[y1 + 2, x0:x1])
        if strict and not all(slab(b) for b in out): continue
        if best is None or len(out) > len(best): best = out
    return sorted(best) if best else None

def panels(fr30, s):
    """Slabs of picture popping in one by one on black (vertical or horizontal), then filling the screen."""
    a, b = int(s["start"] * FPS), min(len(fr30), int(s["end"] * FPS) + 1)
    seq, started = [], False
    for i in range(a, b):            # once slabs are up, later frames are checked loosely (they may be moving)
        w = windows(fr30[i], strict=not started)
        started = started or bool(w)
        seq.append((i / FPS, w))
    pops, boxes, black_from, fill, prev = [], [], None, None, 0
    for t, w in seq:
        if w is None or (boxes and len(w) < prev):
            if boxes:                                         # the slabs merged / the picture fills the frame: done
                fill = round(t, 3); break
            continue
        if black_from is None: black_from = round(t, 3)
        if len(w) > prev:
            far = sorted(w, key=lambda bx: -min([abs(bx[0] - o[0]) + abs(bx[0] + bx[2] - o[0] - o[2]) for o in boxes] or [9]))
            for bx in far[:len(w) - prev]:
                boxes.append(bx); pops.append(round(t, 3))
            prev = len(w)
    # real pops are distinct beats apart, not one smear of frames
    if len(pops) >= 2 and min(np.diff(pops)) < 0.1: return None
    if len(pops) < 2: return None
    if fr30[a].mean() < 3: black_from = round(s["start"], 3)     # the shot opens on black
    orient = "vertical" if np.mean([bx[3] / max(1e-6, bx[2]) for bx in boxes]) > 1 else "horizontal"
    return dict(type="panels", orientation=orient, boxes=[[round(v, 4) for v in bx] for bx in boxes], ticks=pops,
                black_from=black_from, fill=fill or round(s["end"], 3))

# ---------- tone changes and punch-ins ----------
def edges(gray):
    """Normalised edge map: the picture's structure, unchanged by a tone/colour shift."""
    import cv2
    x = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.2)
    m = cv2.magnitude(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1))
    return (m - m.mean()) / (m.std() + 1e-6)

def same_structure(a, b):
    ea, eb = edges(a), edges(b)
    return float((ea * eb).mean())

def jumps(fr30, g, s):
    """Inside a shot: one-frame jumps that keep the place but change the zoom (punch-in/out) or the look (tone)."""
    a, b = int(s["start"] * FPS) + 2, min(len(g), int(s["end"] * FPS))
    out = []
    for i in range(a, b):
        if np.abs(g[i].astype(np.float32) - g[i - 1]).mean() < 10: continue
        r = relate(g[i - 1], g[i])
        if r is None: continue
        ev = dict(t=round(i / FPS, 3))
        if abs(r[0] - 1) > 0.06: ev.update(type="punch-in" if r[0] > 1 else "punch-out", zoom=round(r[0], 3))
        tj = tone_jump(fr30[i - 1], fr30[i])
        if tj: ev.update(tone=tj); ev.setdefault("type", "tone")
        if "type" in ev and not (out and ev["t"] - out[-1]["t"] < 0.07): out.append(ev)
    return out

# ---------- strips to look at ----------
def strips(video, shots, out, per=16, fps=10):
    from PIL import Image, ImageDraw
    tw, th = 90, 160
    im = Image.new("RGB", (60 + per * (tw + 2), len(shots) * (th + 16) + 4), (20, 20, 20)); d = ImageDraw.Draw(im)
    fr = frames(video, fps, tw, th)
    for r, s in enumerate(shots):
        y = 4 + r * (th + 16)
        d.text((4, y + 4), f"{s['n']}", fill=(255, 215, 150)); d.text((4, y + 20), f"{s['start']:.2f}s", fill=(200, 200, 200))
        d.text((4, y + 36), s.get("transition_in", "")[:8], fill=(150, 200, 255))
        d.text((4, y + 52), s.get("motion", "")[:8], fill=(150, 255, 180))
        for c in range(per):
            i = int(round(s["start"] * fps)) + c
            if i >= len(fr) or i / fps >= s["end"]: break
            im.paste(Image.fromarray(fr[i]), (60 + c * (tw + 2), y))
            d.text((62 + c * (tw + 2), y + th + 1), f"{i / fps:.1f}", fill=(140, 140, 140))
    im.save(out, quality=85)
    return out

def analyse(video, shots, work, onsets=()):
    """Style of the reference -> dict(grade, effects, texts) and each shot gains transition_in/tdur_in/motion."""
    import cv2
    fr30 = frames(video, FPS, 180, 320)
    if not len(fr30): return {}
    g = np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in fr30]).astype(np.float32)
    Lm = g.mean(axis=(1, 2))
    d = np.zeros(len(g)); d[1:] = np.abs(g[1:] - g[:-1]).mean(axis=(1, 2))
    sharp = np.array([cv2.Laplacian(x, cv2.CV_32F).var() for x in g])
    motions = {}
    big = frames(video, 10, 270, 480)
    for i, s in enumerate(shots):
        s["transition_in"], s["tdur_in"] = transition_into(Lm, d, s["start"], sharp) if i else ("cut", 0)
        a, b = int((s["start"] + 0.15) * 10), int((s["end"] - 0.15) * 10)
        if b - a >= 3 and b < len(big):
            ga, gb = cv2.cvtColor(big[a], cv2.COLOR_RGB2GRAY), cv2.cvtColor(big[b], cv2.COLOR_RGB2GRAY)
            sc, tx = camera_move(ga, gb)
        else:
            sc, tx = 1.0, 0.0
        motions[s["n"]] = (sc, tx)
        s["motion"], s["motion_amount"] = motion_name(sc, tx)
    effects, texts = analyse_text(video, fr30, shots, motions, list(onsets), len(fr30) / FPS)
    for s in shots:
        s["effects"] = effects.get(s["n"], [])
        p = panels(fr30, s)
        if p: s["effects"].append(p)
        # jumps, except where another effect already explains the change: panels popping in, or the
        # zoom ramp of a zoom-blur transition at either end of the shot
        nxt = shots[shots.index(s) + 1] if shots.index(s) + 1 < len(shots) else {}
        quiet = [(p["black_from"], p["fill"] + 0.1)] if p else []
        if s.get("transition_in") == "zoom-blur": quiet.append((s["start"], s["start"] + 0.25))
        if nxt.get("transition_in") == "zoom-blur": quiet.append((s["end"] - max(0.3, nxt.get("tdur_in", 0)), s["end"]))
        s["effects"] += [e for e in jumps(fr30, g, s) if not any(a <= e["t"] <= b for a, b in quiet)]
        # across the cut into this shot: same place but a new look or zoom = a match cut (lights on, punch-in)
        c = int(round(s["start"] * FPS))
        # only across a hard cut from a lit frame: out of a dip to black, a flash or a zoom-blur, the "jump" in
        # look is the transition itself (a x3.7 brightness "match cut" out of a black dip blew a shot out to white)
        if 2 <= c < len(g) and s["n"] > 1 and s.get("transition_in", "cut") == "cut" and look_of(fr30[c - 1])[0] > 0.12:
            r = relate(g[c - 1], g[c])
            if r is not None:
                tj = tone_jump(fr30[c - 1], fr30[c])
                s["match_cut"] = dict(zoom=round(r[0], 3), tone=tj)
        # a second text reveal just below the first in the same shot is its second line (one sign, two lines)
        tr = [e for e in s["effects"] if e["type"] == "text-reveal"]
        for e2 in tr[1:]:
            e1 = tr[0]
            if e2["box"][1] > e1["box"][1]:
                e1["lines"] += e2["lines"]; e1["steps"] = sorted(set(e1["steps"] + e2["steps"]))
                e1["ticks"] = sorted(set(e1["ticks"] + e2["ticks"])); s["effects"].remove(e2)
    out = dict(grade=grade(fr30), texts=texts)
    out["strips"] = strips(video, shots, os.path.join(work, "reference_strips.jpg"))
    return out
