"""Effects copied from the reference, applied to the user's footage. Every timing is in seconds from the
start of the shot, taken from the reference (so they land on the same beat, half beat or tick).

A shot's "effect" list (plan.json) can hold:
  {"type": "text-reveal", "src": FILE, "time": T, "lines": [{"text", "box": [x, y, w, h]}, ...],
   "ticks": [...], "dark_from": 0.1}
        Real lettering in the footage (a sign) goes dark and lights up letter by letter on the ticks.
        Built as the shot's source clip by reveal(): the letters are lifted off the wall, the wall is
        rebuilt behind them, then each letter comes back on its tick (a small bright flick).
  {"type": "panels", "boxes": [[x, y, w, h], ...], "ticks": [...], "black_from": 0, "fill": 0.8}
        Black screen; slabs of the picture (vertical or horizontal) pop in one per tick, then open to full frame.
  {"type": "punch-in" | "punch-out" | "tone", "t": T, "zoom": 1.15, "tone": {"brightness", "saturation", "warmth"}}
        From t on, the picture jumps closer/wider and/or changes look in one frame.
  {"type": "match-tone", "tone": {...}, "zoom": 1.09}
        The whole shot in a new look (the second half of a "lights on" match cut).
  {"type": "zoom-blur-in" | "zoom-blur-out", "dur": 0.3}
        The zoom ramp of a zoom-blur transition, baked into the shot's head / tail.
  {"type": "whip-left-out" | "whip-left-in" (and right/up/down), "dur": 0.25}
        The two halves of a whip pan: slide plus directional motion blur, baked into the tail / head.
  Cinematic effects (cine.py): light-leak, flare, shake, particles (snow/dust/bokeh), steam, and the
  subject effects bg-blur, color-pop, text-behind (Apple Vision cut-out).

post(path, effects, fps) rewrites a rendered shot clip with the frame effects above.
"""
import os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))

# ---------------- frame pipe ----------------
# Frames are float32 RGB on a 0-255 scale. 4K clips are read and written as 16-bit RGB (rgb48), so grades,
# zooms and glows never band; drafts use 8-bit. The clip is streamed a frame at a time (a 4K shot held whole
# would need several GB).
def _deep(path):
    return path.endswith(".mov")

def enc_args(path):
    from common import quality
    return quality({"quality": "4k" if _deep(path) else "draft"})["enc"]

def iter_frames(path):
    from common import probe
    info = probe(path)
    w, h = info["width"], info["height"]
    deep = _deep(path)
    bpp = 6 if deep else 3
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt",
                          "rgb48le" if deep else "rgb24", "-"], stdout=subprocess.PIPE)
    size = w * h * bpp
    while True:
        b = p.stdout.read(size)
        if len(b) < size: break
        a = np.frombuffer(b, "<u2" if deep else np.uint8).reshape(h, w, 3).astype(np.float32)
        yield a / 257.0 if deep else a
    p.stdout.close(); p.wait()

class Writer:
    def __init__(self, path, w, h, fps):
        self.deep = _deep(path)
        self.p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt",
                                   "rgb48le" if self.deep else "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
                                  + enc_args(path) + ["-an", path], stdin=subprocess.PIPE)
    def write(self, f):
        if self.deep: self.p.stdin.write(np.ascontiguousarray(np.clip(f * 257.0, 0, 65535).astype("<u2")).tobytes())
        else: self.p.stdin.write(np.ascontiguousarray(np.clip(f + 0.5, 0, 255).astype(np.uint8)).tobytes())
    def close(self):
        self.p.stdin.close(); return self.p.wait()

def read_frames(path):
    return np.stack([f for f in iter_frames(path)])

def write_frames(frames, path, fps):
    h, w = frames.shape[1:3]
    wr = Writer(path, w, h, fps)
    for f in frames: wr.write(np.asarray(f, np.float32))
    wr.close()

# ---------------- per-frame helpers ----------------
def zoom(f, z, cx=0.5, cy=0.5):
    import cv2
    if abs(z - 1) < 1e-3: return f
    h, w = f.shape[:2]
    M = np.float32([[z, 0, (1 - z) * cx * w], [0, z, (1 - z) * cy * h]])
    return cv2.warpAffine(f, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

def zoom_blur(f, strength):
    """Radial (zoom) blur: the average of the frame scaled up a little, several times."""
    if strength <= 0.002: return f
    acc = np.zeros(f.shape, np.float32)
    n = 8
    for k in range(n): acc += zoom(f, 1 + strength * k / (n - 1))
    return acc / n

def tone(f, t):
    """Apply a tone jump: brightness x, saturation x, warmth + (red up / blue down)."""
    if not t: return f
    x = np.array(f, np.float32)
    x *= float(t.get("brightness", 1))
    s = float(t.get("saturation", 1))
    if abs(s - 1) > 1e-3:
        g = x.mean(axis=2, keepdims=True); x = g + (x - g) * s
    w = float(t.get("warmth", 0)) * 255 / 2
    x[..., 0] += w; x[..., 2] -= w
    return np.clip(x, 0, 255)

def lerp_box(b, t):
    x, y, w, h = b
    return [x * (1 - t), y * (1 - t), w + (1 - w) * t, h + (1 - h) * t]

WHIPS = ("whip-left", "whip-right", "whip-up", "whip-down")
SUBJECT = ("bg-blur", "color-pop", "text-behind")

# ---------------- the frame pass ----------------
def post(path, effects, fps):
    """Apply the frame effects of one shot to its rendered clip, in place (streamed frame by frame)."""
    import cine
    from common import probe
    effects = [e for e in effects or [] if e.get("type") != "text-reveal"]
    if not effects: return
    info = probe(path)
    W, H = info["width"], info["height"]
    n = int(round(info["duration"] * fps)) or 1
    sub = [e for e in effects if e["type"] in SUBJECT]
    subject = cine.Subject(sub, W, H) if sub else None
    layers = [cine.Particles(e, W, H) if e["type"] == "particles" else cine.Steam(e, W, H)
              for e in effects if e["type"] in ("particles", "steam")]
    tmp = path[:-4] + "_fx" + path[-4:]
    wr = Writer(tmp, W, H, fps)
    for i, f in enumerate(iter_frames(path)):
        t = i / fps
        if subject: f = subject.apply(f, t)          # on the clean picture, before zooms and overlays
        z = 1.0
        for e in effects:
            ty = e["type"]
            if ty == "match-tone":
                f = tone(f, e.get("tone")); z *= float(e.get("zoom", 1))
            elif ty in ("punch-in", "punch-out", "tone") and t >= float(e["t"]) - 1e-6:
                z *= float(e.get("zoom", 1))
                if e.get("tone"): f = tone(f, e["tone"])
        f = zoom(f, z)
        for e in effects:
            ty = e["type"]
            if ty == "shake":
                f = cine.apply_shake(f, *cine.shake_offset(t, e))
            elif ty == "zoom-blur-out":
                d = float(e.get("dur", 0.3)); k = (t - (n / fps - d)) / d
                if k > 0: f = zoom_blur(zoom(f, 1 + 0.25 * k * k), 0.12 * k)
            elif ty == "zoom-blur-in":
                d = float(e.get("dur", 0.3)); k = 1 - t / d
                if k > 0: f = zoom_blur(zoom(f, 1 + 0.25 * k * k), 0.12 * k)
            elif ty.endswith("-out") and ty[:-4] in WHIPS:
                d = float(e.get("dur", 0.25)); k = (t - (n / fps - d)) / d
                if k > 0: f = cine.whip(f, min(1.0, k), ty[:-4], True)
            elif ty.endswith("-in") and ty[:-3] in WHIPS:
                d = float(e.get("dur", 0.25)); k = 1 - t / d
                if k > 0: f = cine.whip(f, min(1.0, k), ty[:-3], False)
        for e in effects:
            if e["type"] != "panels": continue
            ticks = [float(x) for x in e["ticks"]]; boxes = e["boxes"]
            fill = float(e.get("fill", n / fps)); bf = float(e.get("black_from", 0))
            if t < bf: continue
            open_t = max(0.08, min(0.2, fill - ticks[-1]))       # the slabs open out to full frame just before fill
            if t >= fill: continue
            k = max(0.0, (t - (fill - open_t)) / open_t)
            m = np.zeros((H, W), bool)
            for b, tk in zip(boxes, ticks):
                if t + 1e-6 < tk: continue
                x, y, w, h = lerp_box(b, k) if k > 0 else b
                m[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)] = True
            f = np.where(m[..., None], f, 0)
        for L in layers: f = L.draw(f, t)
        for e in effects:
            if e["type"] == "light-leak": f = cine.light_leak(f, t, e, n / fps)
            elif e["type"] == "flare": f = cine.flare(f, t, e, n / fps)
        wr.write(f)
    if wr.close() != 0: raise RuntimeError("effects pass failed to write " + tmp)
    os.replace(tmp, path)

# ---------------- text reveal: lettering in the footage lights up letter by letter ----------------
def _lab(x):
    import cv2
    return cv2.cvtColor(x, cv2.COLOR_RGB2LAB).astype(np.float32)

def _poly(W, H, xs, ys):
    x = xs / W; y = ys / H
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y, x ** 3, y ** 3, x * x * y, x * y * y], -1)

def wall_fit(img, ok):
    """Smooth surface (cubic in x, y) fitted per channel to the pixels in ok, robustly (outliers dropped twice)."""
    H, W = ok.shape
    ys, xs = np.nonzero(ok)
    if len(ys) > 40000:
        pick = np.random.default_rng(1).choice(len(ys), 40000, replace=False); ys, xs = ys[pick], xs[pick]
    A = _poly(W, H, xs.astype(np.float32), ys.astype(np.float32))
    vals = img[ys, xs].astype(np.float32)
    use = np.ones(len(ys), bool)
    for _ in range(3):
        coef = np.linalg.lstsq(A[use], vals[use], rcond=None)[0]
        r = np.linalg.norm(vals - A @ coef, axis=1)
        med = np.median(r[use]); use = r < med + 3 * (np.median(np.abs(r[use] - med)) + 1e-3)
    gy, gx = np.mgrid[0:H, 0:W].astype(np.float32)
    return (_poly(W, H, gx.ravel(), gy.ravel()) @ coef).reshape(H, W, img.shape[2]), float(np.median(r[use]))

def letter_mask(crop, box_px):
    """Mask of the lettering inside box_px (x0, y0, x1, y1 in crop pixels): pixels far from the wall surface
    fitted around and behind them (so the wall's own light falloff never counts as lettering)."""
    import cv2
    H, W = crop.shape[:2]
    x0, y0, x1, y1 = box_px
    lab = _lab(crop)
    ring = np.ones((H, W), bool); ring[y0:y1, x0:x1] = False
    # the wall is the dominant colour around the lettering (leaves, garlands, lamps are minorities)
    px = lab[ring].reshape(-1, 3)
    _, lbl, cen = cv2.kmeans(px[::max(1, len(px) // 20000)].astype(np.float32), 3, None,
                             (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 3, cv2.KMEANS_PP_CENTERS)
    main = cen[np.bincount(lbl.ravel()).argmax()]
    ring &= np.linalg.norm(lab - main, axis=2) < 18
    wall, spread = wall_fit(lab, ring)
    dist = np.linalg.norm(lab - wall, axis=2)
    T = float(np.clip(4 * spread + 8, 14, 40))
    inside = np.zeros((H, W), bool); inside[y0:y1, x0:x1] = True
    core = (dist > T) & inside
    m = cv2.morphologyEx(core.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, lab_, st, _ = cv2.connectedComponentsWithStats(m)
    keep = np.zeros_like(m)
    min_a = max(30, int(0.0015 * (x1 - x0) * (y1 - y0)))
    for i in range(1, n):
        if st[i, 4] >= min_a: keep[lab_ == i] = 1
    core = core & (keep > 0)
    inv = (1 - keep).astype(np.uint8); n2, l2, s2, _ = cv2.connectedComponentsWithStats(inv)
    for i in range(1, n2):           # small holes enclosed by a letter (glints) go with it
        x, y, w, h, a = s2[i]
        if x > 0 and y > 0 and x + w < W and y + h < H and a < 0.004 * (x1 - x0) * (y1 - y0): keep[l2 == i] = 1
    for _ in range(3):               # edges, glints and cast shadows hugging the letters
        near = cv2.dilate(keep, np.ones((7, 7), np.uint8)) > 0
        keep[(dist > 0.5 * T) & near] = 1
    keep = cv2.dilate(keep, np.ones((7, 7), np.uint8))
    return keep.astype(np.uint8), core, dist, T

def rebuild_wall(crop, keep, dist, T):
    """The crop with the letters taken off: the wall surface fitted around them, plus the wall's own grain."""
    import cv2
    H, W = keep.shape
    ok = (keep == 0) & (dist < 0.6 * T)
    if ok.sum() < 200: return cv2.inpaint(crop, keep * 255, 9, cv2.INPAINT_TELEA)
    fill, spread = wall_fit(crop.astype(np.float32), ok)
    g = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, (H, W)).astype(np.float32), (0, 0), 0.8)
    plate = np.clip(fill + (g / g.std() * spread * 0.45)[..., None], 0, 255)
    soft = cv2.GaussianBlur(keep.astype(np.float32), (0, 0), 2.5)[..., None]
    return (plate * soft + crop.astype(np.float32) * (1 - soft)).astype(np.uint8)

def split_letters(keep, core, n):
    """Split one line's mask into n letters along its slant: cuts at the emptiest columns near equal-mass points."""
    H, W = keep.shape
    ys, xs = np.nonzero(core)
    if n <= 1 or not len(xs): return [keep > 0]
    yc = ys.mean()
    best = None
    for k in np.arange(-0.6, 0.61, 0.05):                 # script leans: find the slant with the cleanest gaps
        u = xs + k * (ys - yc)
        h, _ = np.histogram(u, bins=120)
        score = (h < 0.15 * h.max()).sum()
        if best is None or score > best[0]: best = (score, k)
    k = best[1]
    u = xs + k * (ys - yc)
    hist, edges = np.histogram(u, bins=240)
    sm = np.convolve(hist, np.ones(5) / 5, mode="same")
    cuts = []
    for q in range(1, n):
        target = np.quantile(u, q / n)
        c = int(np.searchsorted(edges, target)) - 1
        lo, hi = max(0, c - 240 // (2 * n)), min(len(sm) - 1, c + 240 // (2 * n))
        j = lo + int(np.argmin(sm[lo:hi + 1]))
        cuts.append(edges[j])
    gy, gx = np.mgrid[0:H, 0:W]
    idx = np.digitize(gx + k * (gy - yc), sorted(cuts))
    return [(keep > 0) & (idx == i) for i in range(n)]

def reveal(e, canvas, fps, n_frames, out):
    """Build the text-reveal source clip (canvas size, not graded: render.py grades it like any clip)."""
    import cv2
    from common import probe, canvas_filter
    import ocr
    cw, ch = canvas
    info = probe(e["src"])
    vf = canvas_filter(info, cw, ch, float(e.get("fx", .5)), float(e.get("fy", .5)))
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{float(e['time']):.3f}", "-i", e["src"], "-frames:v", "1",
                          "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    frame = np.frombuffer(raw, np.uint8).reshape(ch, cw, 3).copy()
    off = frame.copy()
    parts = []          # (mask, line index)
    for li, line in enumerate(e["lines"]):
        x, y, w, h = line["box"]
        X0, Y0, X1, Y1 = int(x * cw), int(y * ch), int((x + w) * cw), int((y + h) * ch)
        pad = int(0.35 * (Y1 - Y0)) + 8
        cx0, cy0, cx1, cy1 = max(0, X0 - pad), max(0, Y0 - pad), min(cw, X1 + pad), min(ch, Y1 + pad)
        crop = off[cy0:cy1, cx0:cx1]
        keep, core, dist, T = letter_mask(crop, (X0 - cx0, Y0 - cy0, X1 - cx0, Y1 - cy0))
        # stay near this line's own text, and out of the other lines' boxes (each line lights on its own ticks)
        lim = np.zeros(keep.shape, bool); m_ = int(0.15 * (Y1 - Y0)) + 4
        lim[max(0, Y0 - cy0 - m_):Y1 - cy0 + m_, max(0, X0 - cx0 - m_):X1 - cx0 + m_] = True
        for lj, other in enumerate(e["lines"]):
            ox, oy, ow, oh = other["box"]
            if lj == li or ow * oh >= w * h: continue          # overlapping boxes: the smaller (inner) line keeps its letters
            p2 = 3
            a0, b0 = int(oy * ch) - cy0 - p2, int((oy + oh) * ch) - cy0 + p2
            a1, b1 = int(ox * cw) - cx0 - p2, int((ox + ow) * cw) - cx0 + p2
            lim[max(0, a0):max(0, b0), max(0, a1):max(0, b1)] = False
        keep = (keep * lim).astype(np.uint8); core = core & lim
        off[cy0:cy1, cx0:cx1] = rebuild_wall(crop, keep, dist, T)
        for m in split_letters(keep, core, max(1, len(ocr.letters(line["text"])))):
            full = np.zeros((ch, cw), bool); full[cy0:cy1, cx0:cx1] = m
            parts.append((full, li))
    # who lights on which tick: line 1 letter by letter; later lines share the remaining ticks in equal groups;
    # ticks left over flick the whole sign
    ticks = [float(t) for t in e.get("ticks") or []]
    l1 = [p for p in parts if p[1] == 0]; rest = [p for p in parts if p[1] > 0]
    groups = []
    if len(ticks) >= len(l1):
        groups += [[p[0]] for p in l1]
        left = len(ticks) - len(l1)
        if rest and left:
            g = np.array_split(np.arange(len(rest)), min(left, len(rest)))
            groups += [[rest[i][0] for i in grp] for grp in g]
        elif rest:
            groups[-1] += [p[0] for p in rest]
    else:
        g = np.array_split(np.arange(len(parts)), max(1, len(ticks)))
        groups = [[parts[i][0] for i in grp] for grp in g]
    flicks = ticks[len(groups):]
    soft = [cv2.GaussianBlur(np.any(gr, axis=0).astype(np.float32), (0, 0), 2)[..., None] for gr in groups]
    on = [round(t * fps) for t in ticks[:len(groups)]]
    lit = max(0, round(float(e["dark_from"]) * fps)) if e.get("dark_from") is not None else 0
    F, O = frame.astype(np.float32), off.astype(np.float32)
    wr = Writer(out, cw, ch, fps)
    for i in range(n_frames):
        if i < lit:
            wr.write(F); continue
        x = O.copy()
        for m, t0 in zip(soft, on):
            if i >= t0:
                pop = 1 + 0.12 * max(0, 1 - (i - t0) / 3) + sum(0.10 * max(0, 1 - abs(i - round(fl * fps)) / 3) for fl in flicks)
                x = x * (1 - m) + np.clip(F * pop, 0, 255) * m
        wr.write(x)
    wr.close()
    return out
