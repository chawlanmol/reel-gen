"""Cinematic effects for reel-gen: film LUTs, the reel-wide finish (halation, bloom, vignette, grain),
speed ramps, and the per-frame effects fx.py draws (light leaks, lens flares, camera shake, whip pans,
snow/dust/bokeh/steam overlays, and subject effects from an Apple Vision cut-out).

Frames here are float32 RGB on a 0-255 scale (fx.py reads 16-bit in 4K, so nothing bands), and every size
is relative to the frame, so an effect looks the same at 1080 and 4K.

Plan fields (see references/plan-format.md):
  plan["finish"]  "film" | "soft" | "punchy" | "clean" or {lut, grain, halation, bloom, vignette}
  shot["ramp"]    "slow-mid" | "ramp-in" | "ramp-out" | "hit" or [[fraction, speed], ...]
  shot["subject"] "bg-blur" | "color-pop"     shot["overlay"] "snow" | "dust" | "bokeh" | "steam" | "light-leak" | "flare"
  shot["effect"]  also takes {"type": "light-leak" | "flare" | "shake" | "particles" | "steam" | "bg-blur" |
                  "color-pop" | "text-behind", ...}: see the functions below for their fields.
"""
import functools, math, os
import numpy as np

LUT_DIR = os.path.expanduser("~/.cache/reel-gen-luts")

# ---------------- film LUTs (generated once, 33^3 .cube) ----------------
def _smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)

def _grade(rgb, name):
    """rgb (..., 3) in 0-1, display referred -> graded."""
    r = rgb.copy()
    lum = r @ np.array([0.2126, 0.7152, 0.0722])
    def sat(x, k):
        l = (x @ np.array([0.2126, 0.7152, 0.0722]))[..., None]; return l + (x - l) * k
    def scurve(x, k):   # contrast around mid grey, soft shoulder and toe
        return x + k * (x - 0.5) * (1 - np.abs(2 * x - 1)) * 0.9
    sh, hi = (1 - _smooth(lum, 0.05, 0.45))[..., None], _smooth(lum, 0.5, 0.95)[..., None]
    if name == "film-warm":            # Kodak-ish: warm highlights, faintly teal shadows, lifted blacks, rolled-off top
        r = scurve(r, 0.35)
        r += sh * np.array([-0.015, 0.005, 0.02]) + hi * np.array([0.035, 0.01, -0.03])
        r = sat(r, 0.92); r = 0.025 + r * 0.955
    elif name == "teal-orange":        # blockbuster: skin and highlights to orange, shadows to teal
        r = scurve(r, 0.45)
        r += sh * np.array([-0.04, 0.01, 0.035]) + hi * np.array([0.045, 0.012, -0.04])
        r = sat(r, 1.05); r = 0.015 + r * 0.975
    elif name == "cafe-mocha":         # soft brown cafe: low contrast, faded blacks, greens quietened
        r = scurve(r, 0.15)
        r += np.array([0.02, 0.005, -0.025]) * (0.4 + 0.6 * hi)
        l = (r @ np.array([0.2126, 0.7152, 0.0722]))[..., None]
        green = np.clip(r[..., 1:2] - np.maximum(r[..., 0:1], r[..., 2:3]), 0, 1)
        r = sat(r - green * 0.6, 0.85); r = 0.055 + r * 0.91
    elif name == "bleach":             # bleach bypass: silvery, contrasty, half the colour
        r = scurve(r, 0.6); r = sat(r, 0.55); r = 0.01 + r * 0.97
    return np.clip(r, 0, 1)

LUTS = ("film-warm", "teal-orange", "cafe-mocha", "bleach")

def lut_path(name):
    """Bundled LUT name -> .cube path (written on first use), or a .cube path as is."""
    if name.endswith(".cube"): return name if os.path.exists(name) else None
    if name not in LUTS: return None
    p = os.path.join(LUT_DIR, name + ".cube")
    if os.path.exists(p): return p
    os.makedirs(LUT_DIR, exist_ok=True)
    n = 33
    g = np.linspace(0, 1, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # .cube order: red fastest
    out = _grade(np.stack([r, gg, b], -1).reshape(-1, 3), name)
    with open(p + ".tmp", "w") as f:
        f.write(f'TITLE "reel-gen {name}"\nLUT_3D_SIZE {n}\n')
        f.write("\n".join(f"{x:.6f} {y:.6f} {z:.6f}" for x, y, z in out)); f.write("\n")
    os.replace(p + ".tmp", p)
    return p

def lut_filter(name):
    p = lut_path(name)
    return f"lut3d=file='{p}':interp=tetrahedral" if p else ""

# ---------------- the reel-wide finish (assemble.py, after the shots are joined, before text) ----------------
FINISHES = {
    "film":   {"lut": "film-warm", "halation": 0.35, "bloom": 0.15, "vignette": 0.3, "grain": 0.35},
    "soft":   {"lut": "cafe-mocha", "halation": 0.2, "bloom": 0.35, "vignette": 0.2, "grain": 0.2},
    "punchy": {"lut": "teal-orange", "halation": 0.15, "bloom": 0.1, "vignette": 0.35, "grain": 0.25},
    "clean":  {"grain": 0.12, "vignette": 0.12},
}

def finish_spec(plan):
    f = plan.get("finish")
    if not f or f == "none": return {}
    return dict(FINISHES.get(f, {})) if isinstance(f, str) else dict(f)

def finish_chain(plan, W, H, pix, label_in, label_out):
    """filter_complex pieces for the finish: LUT and glows in RGB, vignette and grain in YUV. Returns (filters, [])."""
    f = finish_spec(plan)
    if not f: return [f"[{label_in}]null[{label_out}]"], []
    deep = "10" in pix
    rgb = "gbrp10le" if deep else "gbrp"
    fc, cur, k = [], label_in, 0
    def nxt():
        nonlocal k; k += 1; return f"fin{k}"
    if f.get("lut"):
        lf = lut_filter(f["lut"])
        if lf:
            o = nxt(); fc.append(f"[{cur}]{lf}[{o}]"); cur = o
    # halation: the brightest highlights bleed a red-orange glow (film's red layer); bloom: a softer white glow
    for key, thr, sig, mix in (("halation", 0.78, 0.012, "rr=1:gg=0.38:bb=0.12"), ("bloom", 0.62, 0.03, "rr=1:gg=1:bb=1")):
        a = float(f.get(key) or 0)
        if a <= 0: continue
        s = max(2.0, sig * W)
        base, hl, o = nxt(), nxt(), nxt()
        fc.append(f"[{cur}]format={rgb},split[{base}][{hl}x]")
        # the glow is soft, so it is blurred at quarter size and scaled back (16x less work at 4K)
        fc.append(f"[{hl}x]curves=all='0/0 {thr:.2f}/0 1/1',scale={W // 4}:{H // 4}:flags=area,gblur=sigma={s / 4:.1f}:steps=2,"
                  f"scale={W}:{H}:flags=bicubic,colorchannelmixer={mix}[{hl}]")
        fc.append(f"[{base}][{hl}]blend=all_mode=screen:all_opacity={min(1, a):.3f}[{o}]")
        cur = o
    # vignette and grain in YUV (no RGB round trip): grain is temporal noise on luma only, like film's
    o = nxt(); fc.append(f"[{cur}]format={pix}[{o}]"); cur = o
    v = float(f.get("vignette") or 0)
    if v > 0:
        o = nxt()
        fc.append(f"[{cur}]vignette=angle={0.25 + 0.6 * min(1, v):.3f}:mode=forward:eval=init[{o}]"); cur = o
    g = float(f.get("grain") or 0)
    if g > 0:
        o = nxt()
        fc.append(f"[{cur}]noise=c0s={4 + 14 * min(1, g):.1f}:c0f=t[{o}]"); cur = o
    fc.append(f"[{cur}]format={pix}[{label_out}]")
    gi = []
    return fc, gi

# ---------------- speed ramps (render.py) ----------------
RAMPS = {
    "slow-mid": [[0, 1.6], [0.3, 0.4], [0.7, 0.4], [1, 1.6]],   # rush in, hang on the moment, rush out
    "ramp-in":  [[0, 2.0], [0.45, 0.45], [1, 0.45]],            # fast, then slow on the action
    "ramp-out": [[0, 0.45], [0.55, 0.45], [1, 2.0]],            # slow, then speeds away into the cut
    "hit":      [[0, 1.0], [0.4, 1.0], [0.5, 0.3], [0.75, 0.3], [1, 1.2]],   # real time, sudden slow-mo on the beat
}

def ramp_keys(r):
    k = RAMPS.get(r) if isinstance(r, str) else r
    if not k: return None
    k = sorted([float(a), max(0.1, float(b))] for a, b in k)
    if k[0][0] > 0: k.insert(0, [0.0, k[0][1]])
    if k[-1][0] < 1: k.append([1.0, k[-1][1]])
    return k

def ramp_speed(keys, u):
    """Eased (smoothstep) speed at shot fraction u."""
    for (a, sa), (b, sb) in zip(keys, keys[1:]):
        if u <= b:
            t = 0 if b == a else (u - a) / (b - a); t = t * t * (3 - 2 * t)
            return sa + (sb - sa) * t
    return keys[-1][1]

def ramp_map(keys, D, n=40):
    """Output time 0..D -> source time, sampled: [(src, out), ...] and the source seconds used."""
    pts, src = [(0.0, 0.0)], 0.0
    steps = 400
    for i in range(steps):
        u0, u1 = i / steps, (i + 1) / steps
        src += ramp_speed(keys, (u0 + u1) / 2) * D / steps
        if (i + 1) % (steps // n) == 0: pts.append((src, u1 * D))
    return pts, src

def ramp_setpts(keys, D):
    """setpts expression mapping source time T to output time (piecewise linear, nested ifs)."""
    pts, total = ramp_map(keys, D)
    expr = f"{pts[-1][1]:.5f}+(T-{pts[-1][0]:.5f})*{(pts[-1][1] - pts[-2][1]) / max(1e-6, pts[-1][0] - pts[-2][0]):.5f}"
    for (s0, o0), (s1, o1) in reversed(list(zip(pts, pts[1:]))):
        k = (o1 - o0) / max(1e-6, s1 - s0)
        expr = f"if(lt(T,{s1:.5f}),{o0:.5f}+(T-{s0:.5f})*{k:.5f},{expr})"
    return f"setpts='({expr})/TB'", total

# ---------------- per-frame effects (fx.py calls frame_fx for each frame) ----------------
def env(t, t0, dur, attack=0.25):
    """0 -> 1 -> 0 over [t0, t0 + dur], eased."""
    if dur <= 0 or t < t0 or t > t0 + dur: return 0.0
    u = (t - t0) / dur
    a = min(1.0, u / attack) if attack else 1.0; r = min(1.0, (1 - u) / attack) if attack else 1.0
    return float(np.sin(min(a, r) * np.pi / 2) ** 2)

def hexrgb(h):
    h = str(h).lstrip("#"); return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32)

def screen(f, layer):
    return 255 - (255 - f) * (255 - np.clip(layer, 0, 255)) / 255

def _up(img, W, H):
    import cv2
    return cv2.resize(img, (W, H), interpolation=cv2.INTER_CUBIC)

def light_leak(f, t, e, shot_len):
    """{"type": "light-leak", "t": 0, "dur": 0.8, "color": "#ff7a2e", "strength": 0.7, "side": "left"}:
    a warm glow sweeps across from one edge (screen blend), peaking mid-way."""
    t0, dur = float(e.get("t", 0)), float(e.get("dur") or min(0.9, shot_len))
    a = env(t, t0, dur, 0.4) * float(e.get("strength", 0.7))
    if a <= 0.003: return f
    H, W = f.shape[:2]; w, h = 96, int(96 * H / W)
    u = (t - t0) / dur
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); xx /= w; yy /= h
    side = e.get("side", "left")
    cx = {"left": -0.25 + 0.9 * u, "right": 1.25 - 0.9 * u}.get(side, 0.5); cy = 0.35 + 0.2 * np.sin(u * 2.5)
    d = ((xx - cx) / 0.55) ** 2 + ((yy - cy) / 0.9) ** 2
    glow = np.exp(-d * 2.2)[..., None]
    c1 = hexrgb(e.get("color", "#ff7a2e")); c2 = np.array([255, 214, 150], np.float32)
    layer = glow * (c1 * (1 - glow) + c2 * glow) * a * 1.4
    return screen(f, _up(layer, W, H))

def flare(f, t, e, shot_len):
    """{"type": "flare", "t": 0, "dur": 0.6, "x": 0.7, "y": 0.3, "color": "#9fc7ff", "strength": 0.8}:
    an anamorphic lens flare: bright core, a long horizontal streak and ghosts mirrored through the centre."""
    import cv2
    t0, dur = float(e.get("t", 0)), float(e.get("dur") or min(0.7, shot_len))
    a = env(t, t0, dur, 0.3) * float(e.get("strength", 0.8))
    if a <= 0.003: return f
    H, W = f.shape[:2]; s = 4; w, h = W // s, H // s
    u = (t - t0) / dur
    x, y = (float(e.get("x", 0.7)) - 0.06 * u) * w, float(e.get("y", 0.3)) * h
    col = hexrgb(e.get("color", "#9fc7ff")); warm = np.array([255, 225, 190], np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    core = np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * (0.02 * w) ** 2)))
    halo = np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * (0.09 * w) ** 2))) * 0.35
    streak = np.exp(-((yy - y) ** 2) / (2 * (0.0025 * h + 0.6) ** 2)) * np.exp(-np.abs(xx - x) / (0.7 * w))
    layer = core[..., None] * warm + halo[..., None] * warm * 0.6 + streak[..., None] * col * 1.2
    cx, cy = w / 2, h / 2
    for k, r, c in ((-0.6, 0.035, col), (-1.0, 0.06, warm * 0.6), (0.4, 0.02, col)):   # ghosts on the line through centre
        gx, gy = cx + (x - cx) * k, cy + (y - cy) * k
        layer += (np.exp(-(((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * (r * w) ** 2))) * 0.22)[..., None] * c
    return screen(f, _up(layer * a, W, H))

def shake_offset(t, e):
    """{"type": "shake", "t": 0, "dur": 0.4, "amount": 1}: handheld/impact shake (smooth pseudo-random)."""
    t0, dur = float(e.get("t", 0)), float(e.get("dur", 0.4))
    a = env(t, t0, dur, 0.15) * float(e.get("amount", 1))
    if a <= 0: return 0.0, 0.0, 0.0
    ph = t * 2 * np.pi
    dx = (np.sin(ph * 7.3) + 0.6 * np.sin(ph * 13.1 + 1.3)) * 0.008 * a
    dy = (np.sin(ph * 6.1 + 0.7) + 0.6 * np.sin(ph * 11.7 + 2.1)) * 0.008 * a
    rot = np.sin(ph * 5.3 + 0.4) * 0.6 * a
    return dx, dy, rot

def apply_shake(f, dx, dy, rot):
    import cv2
    if not (dx or dy or rot): return f
    H, W = f.shape[:2]
    z = 1 + 2.5 * (abs(dx) + abs(dy)) + abs(rot) * 0.012
    M = cv2.getRotationMatrix2D((W / 2, H / 2), rot, z); M[0, 2] += dx * W; M[1, 2] += dy * H
    return cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

def whip(f, k, direction, out):
    """One half of a whip pan: k 0..1 (1 at the cut). The picture slides fast toward the cut with a
    directional motion blur; the next shot comes in from the other side."""
    import cv2
    if k <= 0: return f
    H, W = f.shape[:2]
    vx, vy = {"whip-left": (-1, 0), "whip-right": (1, 0), "whip-up": (0, -1), "whip-down": (0, 1)}[direction]
    shift = (k ** 2) * 0.35 * (1 if out else -1)
    blur = 0.18 * k
    acc = np.zeros_like(f); n = 10
    for i in range(n):
        o = shift + blur * (i / (n - 1) - 0.5)
        M = np.float32([[1, 0, vx * o * W], [0, 1, vy * o * H]])
        acc += cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return acc / n

# overlays: particles (snow, dust, bokeh) and steam
class Particles:
    """{"type": "particles", "kind": "snow" | "dust" | "bokeh", "t": 0, "dur": null, "density": 1, "strength": 1}"""
    def __init__(self, e, W, H):
        self.e, self.W, self.H = e, W, H
        kind = e.get("kind", "snow"); self.kind = kind
        n = int({"snow": 140, "dust": 90, "bokeh": 18}[kind] * float(e.get("density", 1)))
        rng = np.random.default_rng(abs(hash(kind)) % 1000 + 3)
        self.x, self.y = rng.random(n), rng.random(n)
        self.z = rng.random(n)                                   # depth: near ones bigger, faster, blurrier
        self.ph = rng.random(n) * 6.28
        self.col = np.array([[255, 255, 255]] * n, np.float32) if kind != "bokeh" else \
            np.array([[255, 196, 120], [255, 160, 90], [255, 230, 180]], np.float32)[rng.integers(0, 3, n)]

    def draw(self, f, t):
        import cv2
        e = self.e
        t0 = float(e.get("t", 0)); dur = e.get("dur")
        a = float(e.get("strength", 1)) * (env(t, t0, float(dur), 0.15) if dur else (1.0 if t >= t0 else 0.0))
        if a <= 0: return f
        W, H = self.W, self.H; s = W / 1080
        layer = np.zeros((H // 2, W // 2, 3), np.float32); hs = 0.5
        for i in range(len(self.x)):
            z = self.z[i]
            if self.kind == "snow":
                x = (self.x[i] + 0.02 * np.sin(t * 1.3 + self.ph[i]) + 0.01 * t) % 1
                y = (self.y[i] + t * (0.05 + 0.12 * z)) % 1
                r, op = (1.5 + 5 * z) * s, 0.55 + 0.45 * z
            elif self.kind == "dust":
                x = (self.x[i] + 0.008 * np.sin(t * 0.7 + self.ph[i]) + 0.004 * t) % 1
                y = (self.y[i] + 0.01 * np.sin(t * 0.5 + self.ph[i] * 2) - 0.006 * t) % 1
                r, op = (0.8 + 2 * z) * s, (0.25 + 0.5 * z) * (0.5 + 0.5 * np.sin(t * 3 + self.ph[i]))
            else:
                x = (self.x[i] + 0.01 * np.sin(t * 0.4 + self.ph[i])) % 1
                y = (self.y[i] - 0.01 * t) % 1
                r, op = (18 + 40 * z) * s, 0.10 + 0.12 * z
            cv2.circle(layer, (int(x * W * hs), int(y * H * hs)), max(1, int(r * hs)), (self.col[i] * op).tolist(), -1, cv2.LINE_AA)
        sig = {"snow": 1.2, "dust": 0.6, "bokeh": 6}[self.kind] * s * hs
        layer = cv2.GaussianBlur(layer, (0, 0), sig)
        return screen(f, _up(layer, W, H) * a)

class Steam:
    """{"type": "steam", "x": 0.5, "y": 0.62, "w": 0.3, "t": 0, "dur": null, "strength": 0.5}:
    wisps rising from (x, y) (the cup), drifting and curling, screened in soft white."""
    def __init__(self, e, W, H):
        import cv2
        self.e, self.W, self.H = e, W, H
        rng = np.random.default_rng(5)
        self.w, self.h = 128, int(128 * H / W)
        n = rng.random((self.h * 2, self.w)).astype(np.float32)
        self.tex = cv2.GaussianBlur(n, (0, 0), 6)
        self.tex = (self.tex - self.tex.min()) / (self.tex.max() - self.tex.min() + 1e-6)

    def draw(self, f, t):
        import cv2
        e = self.e
        t0 = float(e.get("t", 0)); dur = e.get("dur")
        a = float(e.get("strength", 0.5)) * (env(t, t0, float(dur), 0.2) if dur else min(1.0, max(0.0, (t - t0) / 0.3)))
        if a <= 0: return f
        w, h = self.w, self.h
        off = int(t * 0.18 * h) % h
        tex = np.roll(self.tex, -off, axis=0)[:h]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); xx /= w; yy /= h
        x0, y0, sw = float(e.get("x", 0.5)), float(e.get("y", 0.62)), float(e.get("w", 0.3))
        rise = np.clip((y0 - yy) / 0.45, 0, 1)                       # above the source only, fading as it rises
        wob = 0.04 * np.sin(yy * 14 + t * 2.2) * rise
        cone = np.exp(-(((xx - x0 - wob) / (sw * (0.35 + 0.9 * rise))) ** 2) * 2)
        m = np.clip(tex * 1.6 - 0.55, 0, 1) * cone * (rise > 0) * (1 - rise) ** 0.6 * np.clip(rise * 6, 0, 1)
        layer = cv2.GaussianBlur(m, (0, 0), 1.5)[..., None] * np.array([240, 240, 245], np.float32) * a
        return screen(f, _up(layer, self.W, self.H))

# ---------------- subject effects (Apple Vision cut-out) ----------------
def subject_mask(frame_u8, kind="auto"):
    """Soft 0-1 mask of the main subject (person or object) for one RGB frame, via Apple Vision
    (VNGenerateForegroundInstanceMaskRequest; VNGeneratePersonSegmentationRequest for kind="person").
    Returns None off macOS or when nothing stands out."""
    import cv2
    try:
        import Vision, Quartz
    except ImportError:
        return None
    H, W = frame_u8.shape[:2]
    w = 768; h = int(H * w / W)
    small = np.ascontiguousarray(cv2.resize(frame_u8, (w, h), interpolation=cv2.INTER_AREA))
    from Foundation import NSData
    ok, png = cv2.imencode(".png", cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
    if not ok: return None
    data = png.tobytes()
    src = Quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(data, len(data)), None)
    img = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(img, None)
    if kind == "person":
        req = Vision.VNGeneratePersonSegmentationRequest.alloc().init()
        req.setQualityLevel_(Vision.VNGeneratePersonSegmentationRequestQualityLevelAccurate)
        ok, _ = handler.performRequests_error_([req], None)
        res = req.results()
        if not ok or not res: return None
        buf = res[0].pixelBuffer()
    else:
        req = Vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
        ok, _ = handler.performRequests_error_([req], None)
        res = req.results()
        if not ok or not res or not len(res[0].allInstances()): return None
        buf, err = res[0].generateScaledMaskForImageForInstances_fromRequestHandler_error_(res[0].allInstances(), handler, None)
        if buf is None: return None
    m = _pixbuf(buf)
    if m is None: return None
    return cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)

def _pixbuf(buf):
    import Quartz
    Quartz.CVPixelBufferLockBaseAddress(buf, 1)
    try:
        w, h = Quartz.CVPixelBufferGetWidth(buf), Quartz.CVPixelBufferGetHeight(buf)
        bpr = Quartz.CVPixelBufferGetBytesPerRow(buf)
        fmt = Quartz.CVPixelBufferGetPixelFormatType(buf)
        base = Quartz.CVPixelBufferGetBaseAddress(buf)
        raw = bytes(base.as_buffer(bpr * h))
        if fmt == Quartz.kCVPixelFormatType_OneComponent32Float:
            a = np.frombuffer(raw, np.float32).reshape(h, bpr // 4)[:, :w]
        elif fmt == Quartz.kCVPixelFormatType_OneComponent8:
            a = np.frombuffer(raw, np.uint8).reshape(h, bpr)[:, :w].astype(np.float32) / 255
        else:
            return None
        return np.clip(a.astype(np.float32), 0, 1)
    finally:
        Quartz.CVPixelBufferUnlockBaseAddress(buf, 1)

class Subject:
    """Subject effects. The mask is found every 3rd frame (Vision is the slow part), smoothed over time
    and feathered.
      {"type": "bg-blur", "amount": 0.6}            background blurred: a fake shallow depth of field
      {"type": "color-pop", "amount": 1}             the subject in colour, the rest black and white
      {"type": "text-behind", "text": "BELAKU", "t": 0, "dur": null, "y": 0.3, "size": 0.16,
       "color": "#FFFFFF", "font": "poppins:800"}    big text placed behind the subject
    "subject": "person" picks people only; the default is whatever stands out (a cup, a person, a jar)."""
    def __init__(self, effects, W, H):
        self.fx, self.W, self.H = effects, W, H
        self.kind = next((e.get("subject") for e in effects if e.get("subject")), "auto")
        self.m, self.i, self.texts = None, 0, {}

    def mask(self, f):
        import cv2
        if self.i % 3 == 0 or self.m is None:
            m = subject_mask(np.clip(f, 0, 255).astype(np.uint8), self.kind)
            if m is not None:
                m = cv2.GaussianBlur(m, (0, 0), max(1.5, self.W / 600))
                self.m = m if self.m is None else 0.5 * self.m + 0.5 * m
        self.i += 1
        return self.m

    def text_layer(self, e):
        key = id(e)
        if key not in self.texts:
            from PIL import Image, ImageDraw, ImageFont
            import title as T
            W, H = self.W, self.H
            font = ImageFont.truetype(T.font_file(e.get("font", "poppins:800")), max(12, int(float(e.get("size", 0.16)) * W)))
            text = e["text"]
            d = ImageDraw.Draw(Image.new("L", (1, 1)))
            while d.textlength(text, font=font) > 0.94 * W and font.size > 20:
                font = ImageFont.truetype(font.path, font.size - 4)
            m = Image.new("L", (W, H), 0)
            ImageDraw.Draw(m).text(((W - d.textlength(text, font=font)) / 2, float(e.get("y", 0.3)) * H - font.size / 2),
                                   text, font=font, fill=255)
            a = np.asarray(m, np.float32)[..., None] / 255
            self.texts[key] = (a, hexrgb(e.get("color", "#FFFFFF")))
        return self.texts[key]

    def apply(self, f, t):
        import cv2
        m = self.mask(f)
        if m is None: return f
        m3 = m[..., None]
        for e in self.fx:
            ty = e["type"]
            if ty == "bg-blur":
                sig = float(e.get("amount", 0.6)) * 0.012 * self.W
                bg = cv2.GaussianBlur(f, (0, 0), max(1.0, sig))
                f = f * m3 + bg * (1 - m3)
            elif ty == "color-pop":
                g = (f @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
                a = float(e.get("amount", 1))
                f = f * m3 + (f * (1 - a) + g * a) * (1 - m3)
            elif ty == "text-behind":
                t0, dur = float(e.get("t", 0)), e.get("dur")
                k = (env(t, t0, float(dur), 0.15) if dur else min(1.0, max(0.0, (t - t0) / 0.2)))
                if k <= 0: continue
                a, col = self.text_layer(e)
                a = a * k * (1 - m3)             # the subject stays in front
                f = f * (1 - a) + col * a
        return f

# ---------------- shot fields -> effects ----------------
def shot_extras(s, shot_len):
    """The storyboard's simple fields (subject, overlay) as effect entries."""
    out = []
    sub = s.get("subject")
    if sub in ("bg-blur", "color-pop"): out.append({"type": sub})
    ov = s.get("overlay")
    if ov in ("snow", "dust", "bokeh"): out.append({"type": "particles", "kind": ov})
    elif ov == "steam": out.append({"type": "steam"})
    elif ov == "light-leak": out.append({"type": "light-leak", "t": max(0.0, shot_len - 0.9), "dur": 0.9})
    elif ov == "flare": out.append({"type": "flare", "t": 0.1, "dur": min(0.8, shot_len)})
    return out
