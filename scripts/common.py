"""Shared helpers for reel-gen: probing, filters, brand profile, beat grid, cache keys."""
import json, math, os, subprocess, hashlib, functools

FPS = 30
OUT_W, OUT_H = 1080, 1920          # default 9:16 frame (the brand profile's "aspect" can change it)
ASPECTS = {"9:16": (1080, 1920), "4:5": (1080, 1350), "1:1": (1080, 1080)}
# hardware video decoding on Macs (2-3x faster on 4K HEVC); frames come back to normal memory, so filters work
HWDEC = ["-hwaccel", "videotoolbox"] if __import__("sys").platform == "darwin" else []
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")

# Looks. "calm" is the house grade: soft, natural, never brightened.
LOOKS = {
    "calm": "curves=master='0/0.03 0.5/0.5 0.9/0.86 1/0.94',eq=contrast=0.98:saturation=0.97,"
            "colorbalance=rm=0.02:bm=-0.015:rh=0.01:bh=-0.01",
    "natural": "null",
    "warm": "curves=master='0/0.02 0.5/0.5 1/0.96',colorbalance=rm=0.05:gm=0.01:bm=-0.05:rh=0.03:bh=-0.03,eq=saturation=1.04",
    "cool": "curves=master='0/0.02 0.5/0.5 1/0.96',colorbalance=rm=-0.03:bm=0.05:rh=-0.02:bh=0.03",
    "bw": "hue=s=0,eq=contrast=1.06",
}
LOOK_NAMES = list(LOOKS) + ["reference"]
MOTIONS = ("push-in", "push-out", "static", "pan-left", "pan-right")
# transition name -> (xfade name, default seconds). "cut" = hard cut on the beat.
TRANSITIONS = {
    "cut": (None, 0), "dissolve": ("fade", 0.35), "flash": ("fadewhite", 0.25), "dip": ("fadeblack", 0.3),
    "slide-left": ("slideleft", 0.25), "slide-right": ("slideright", 0.25), "zoom": ("zoomin", 0.3),
    "blur": ("hblur", 0.3),
    "zoom-blur": (None, 0.3),          # baked into the two shots by fx.py (zoom ramp + radial blur), joined by a cut
}

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)

def probe(path):
    """Duration, display size (after rotation), fps, HDR flag. Photos get duration 0."""
    info = {"path": path, "photo": path.lower().endswith(PHOTO_EXT)}
    if info["photo"]:
        from PIL import Image
        with Image.open(path) as im:
            info.update(width=im.width, height=im.height, fps=0, duration=0.0, hdr=False)
        return info
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,r_frame_rate,color_transfer:stream_side_data=rotation:stream_tags=rotate:format=duration",
             "-of", "json", path])
    j = json.loads(r.stdout or "{}")
    st = (j.get("streams") or [{}])[0]
    w, h = int(st.get("width", 0)), int(st.get("height", 0))
    rot = 0
    for sd in st.get("side_data_list", []) or []:
        if "rotation" in sd: rot = int(float(sd["rotation"]))
    if not rot and st.get("tags", {}).get("rotate"): rot = int(st["tags"]["rotate"])
    if abs(rot) % 180 == 90: w, h = h, w
    num, den = (st.get("r_frame_rate", "30/1").split(",")[0].split("/") + ["1"])[:2]
    fps = float(num) / float(den or 1)
    tr = st.get("color_transfer", "")
    info.update(width=w, height=h, fps=round(fps, 3), duration=float(j.get("format", {}).get("duration", 0)),
                hdr=tr in ("arib-std-b67", "smpte2084"), transfer=tr)
    return info

def cover_dims(w, h, cw, ch):
    s = max(cw / w, ch / h)
    sw, sh = math.ceil(w * s / 2) * 2, math.ceil(h * s / 2) * 2
    return max(sw, cw), max(sh, ch)

def canvas_filter(info, cw, ch, fx=0.5, fy=0.5):
    """Scale a video/photo to cover the canvas (tone-mapping HDR on the way) and crop around focus fx/fy."""
    sw, sh = cover_dims(info["width"], info["height"], cw, ch)
    x, y = round((sw - cw) * fx), round((sh - ch) * fy)
    if info.get("hdr"):
        print(f"HDR tone-map: {'zscale' if has_zscale() else 'rough eq fallback (no zscale; avconvert proxy preferred)'}", flush=True)
    if info.get("hdr") and not has_zscale():
        # no zscale in this ffmpeg: approximate HLG/PQ -> SDR (install ffmpeg with zimg for true tone-mapping)
        scale = (f"scale={sw}:{sh}:flags=lanczos:in_color_matrix=bt2020:out_color_matrix=bt709,format=yuv420p,"
                 f"eq=contrast=1.06:saturation=1.12:gamma=0.96")
    elif info.get("hdr"):
        scale = (f"zscale=w={sw}:h={sh}:filter=lanczos:t=linear:npl=340,format=gbrpf32le,zscale=p=bt709,"
                 f"tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    else:
        scale = f"scale={sw}:{sh}:flags=lanczos,format=yuv420p"
    return f"{scale},crop={cw}:{ch}:{x}:{y}"

def motion_filter(motion, dur, amount=0.04, OUT_W=OUT_W, OUT_H=OUT_H):
    """From the canvas to the output frame, with a slow move over the shot."""
    D = max(dur, 1 / FPS)
    if motion == "static":
        return f"scale={OUT_W}:{OUT_H}:flags=bicubic,setsar=1"
    if motion in ("pan-left", "pan-right"):
        pw, ph = int(OUT_W * 1.10) // 2 * 2, int(OUT_H * 1.10) // 2 * 2
        xe = f"(iw-ow)*(t/{D:.4f})" if motion == "pan-right" else f"(iw-ow)*(1-t/{D:.4f})"
        return f"scale={pw}:{ph}:flags=bicubic,crop={OUT_W}:{OUT_H}:x='{xe}':y=(ih-oh)/2,setsar=1"
    k = f"min(1,max(0,t/{D:.4f}))"                      # clamped: the frame never gets smaller than the output
    z = f"(1+{amount}*{k})" if motion != "push-out" else f"(1+{amount}*(1-{k}))"
    return (f"scale=w='trunc({OUT_W}*{z}/2)*2':h='trunc({OUT_H}*{z}/2)*2':eval=frame:flags=bicubic,"
            f"crop={OUT_W}:{OUT_H},setsar=1")

def kept(plan):
    return [s for s in plan["shots"] if s.get("keep", True)]

def beat_time(plan, b):
    """Time (s) of beat number b (halves allowed) from the reel's start. Uses the song's real beat
    timestamps when the plan has them (beat_times, from reference.py), else a steady grid of `beat`."""
    beat, bt = float(plan.get("beat", 0.857)), plan.get("beat_times") or []
    if len(bt) < 2: return b * beat
    i = int(math.floor(b))
    if i + 1 < len(bt): return bt[i] + (b - i) * (bt[i + 1] - bt[i])
    return bt[-1] + (b - (len(bt) - 1)) * beat

def grid(plan):
    """Frame-exact beat grid. Each kept shot gets n frames (its beats) and a tail for the transition after it."""
    fps = int(plan.get("fps", FPS))
    shots, b, out = kept(plan), 0.0, []
    for i, s in enumerate(shots):
        f0 = round(beat_time(plan, b) * fps); b += float(s.get("beats", 1)); f1 = round(beat_time(plan, b) * fps)
        tr = s.get("transition", "cut") if i < len(shots) - 1 else "cut"
        xf, dflt = TRANSITIONS.get(tr, (None, 0))
        tdur = float(s.get("tdur", dflt)) if xf else 0.0
        tail = round(tdur * fps) if xf else 0
        tail = min(tail, max(0, (f1 - f0) - 2))
        out.append(dict(shot=s, index=i, start=f0, n=f1 - f0, tail=tail, xfade=xf if tail else None))
    return out

def cache_key(s, n, tail, extra=""):
    parts = [extra, json.dumps(s.get("effect") or [], sort_keys=True), str(s.get("motion_amount", "")), os.path.basename(s["file"]), f"{float(s.get('in', 0)):.3f}", f"{float(s.get('speed', 1)):.3f}",
             str(n), str(tail), s.get("motion", "push-in"), s.get("look", "calm"),
             f"{float(s.get('fx', 0.5)):.3f}", f"{float(s.get('fy', 0.5)):.3f}", str(os.path.getsize(s["file"]))]
    return hashlib.md5("|".join(parts).encode()).hexdigest()[:14]

def load(path):
    with open(path) as f: return json.load(f)

def save(obj, path):
    with open(path, "w") as f: json.dump(obj, f, indent=1)

@functools.lru_cache(None)
def has_zscale():
    return " zscale " in run(["ffmpeg", "-hide_banner", "-filters"]).stdout

AVCONVERT = "/usr/bin/avconvert"

def sdr_proxy(path, info):
    """An iPhone HDR clip (HLG / Dolby Vision) as SDR the way Apple shows it, made by macOS's own converter
    (avconvert: the conversion Photos does for "Most Compatible"), cached; None when the clip isn't HDR or this
    ffmpeg can tone-map it itself (zscale). Without it, canvas_filter's rough conversion leaves the picture
    brighter, greyer and glaring, with orange reds and ashen skin (SmglrBeans, 2026-12-19).
    Apple's H.264 presets give 4K only up to 30 fps: a 24/30 fps or landscape clip gets the 4K one (full detail
    for cropping), a 60 fps vertical clip the 1080x1920 one (the reel's own size, and its 60 fps, so speed
    changes and slow motion use real frames). Same frames and timing as the original."""
    if not info.get("hdr") or info.get("photo") or not os.path.exists(AVCONVERT) or has_zscale(): return None
    st = os.stat(path)
    vertical = info.get("height", 0) > info.get("width", 0)
    pr = "Preset1920x1080" if vertical and info.get("fps", 0) > 30.5 else "Preset3840x2160"
    key = hashlib.md5(f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime}|{pr}".encode()).hexdigest()[:16]
    d = os.path.expanduser("~/.cache/reel-gen-sdr"); out = os.path.join(d, key + ".mov")
    if os.path.exists(out): return out
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f"{key}.{os.getpid()}.tmp.mov")
    r = subprocess.run([AVCONVERT, "-s", path, "-o", tmp, "-p", pr, "--replace"], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(tmp):
        print(f"avconvert failed on {os.path.basename(path)}: {(r.stderr or r.stdout)[-300:]}", flush=True)
        return None
    os.replace(tmp, out)
    return out

@functools.lru_cache(None)
def _profile(path):
    return load(path) if path and os.path.exists(path) else {}

def brand(plan):
    """The brand profile named in plan["profile"] (brand-profile.json), or {}."""
    return _profile(plan.get("profile", ""))

def preset(plan):
    b = brand(plan)
    return b.get("presets", {}).get(plan.get("preset") or b.get("default_preset", ""), {})

def dims(plan):
    """(out_w, out_h, canvas, interp_canvas) for the profile's aspect ratio."""
    w, h = ASPECTS.get(brand(plan).get("aspect", "9:16"), (OUT_W, OUT_H))
    ev = lambda x: int(x) // 2 * 2
    return w, h, (ev(w * 4 / 3), ev(h * 4 / 3)), (ev(w * 1.1), ev(h * 1.1))

def _frame_stats(src, t, info, fx, fy):
    import numpy as np
    w, h = 180, 320
    ss = [] if info.get("photo") else ["-ss", f"{max(0.0, t):.3f}"]
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error"] + ss + ["-i", src, "-frames:v", "1", "-vf",
                        canvas_filter(info, w * 2, h * 2, fx, fy) + f",scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True)
    if len(r.stdout) != w * h * 3: return None
    x = np.frombuffer(r.stdout, np.uint8).reshape(-1, 3).astype(np.float32)
    luma = x @ np.array([0.299, 0.587, 0.114], np.float32)
    hsv_sat = (x.max(1) - x.min(1)) / np.maximum(1.0, x.max(1))
    return dict(mean=[float(v) for v in x.mean(0)], std=[float(v) for v in x.std(0)],
                black=float(np.percentile(luma, 2)) / 255, white=float(np.percentile(luma, 98)) / 255,
                saturation=float(hsv_sat.mean()), warmth=float(x[:, 0].mean() - x[:, 2].mean()) / 255)

def source_stats(src, t, info, fx=0.5, fy=0.5):
    """RGB mean/std + black/white/saturation/warmth of a shot as framed, median of
    3 frames (t, t+0.7, t+1.4) so one odd frame cannot skew the grade. Cached."""
    key = hashlib.md5(f"{src}|{os.path.getsize(src)}|{t:.2f}|{fx:.3f}|{fy:.3f}|v2".encode()).hexdigest()[:16]
    p = os.path.join(os.path.expanduser("~/.cache/reel-gen-stats"), key + ".json")
    if os.path.exists(p): return load(p)
    import numpy as np
    times = [t] if info.get("photo") else [t, t + 0.7, t + 1.4]
    got = [g for g in (_frame_stats(src, tt, info, fx, fy) for tt in times) if g]
    if not got:
        st = dict(mean=[128.0] * 3, std=[50.0] * 3, black=0.0, white=1.0, saturation=0.3, warmth=0.0)
    else:
        med = lambda vals: float(np.median(vals))
        st = dict(mean=[med([g["mean"][c] for g in got]) for c in range(3)],
                  std=[med([g["std"][c] for g in got]) for c in range(3)],
                  black=med([g["black"] for g in got]), white=med([g["white"] for g in got]),
                  saturation=med([g["saturation"] for g in got]), warmth=med([g["warmth"] for g in got]))
    os.makedirs(os.path.dirname(p), exist_ok=True); save(st, p)
    return st

def reference_look(plan, stats):
    """Grade v2: the reference's colour on this shot, using everything style.grade()
    measured (mean/std, black/white points, contrast, saturation, warmth), not only
    a per-channel affine. Chain: curves (black/white + gentle S from contrast) ->
    eq saturation -> colorbalance warmth -> affine at reduced strength.
    plan look_strength default 0.85 (0.7 washed out). Falls back gracefully when
    older reference.json / stats lack the extra fields."""
    ref = plan.get("reference_look") or {}
    if not ref.get("mean"): return LOOKS["natural"]
    a = float(plan.get("look_strength", 0.85))
    parts = []
    # black/white points: move source black/white toward reference's, strength-scaled
    sb, sw = float(stats.get("black", 0.0)), float(stats.get("white", 1.0))
    rb, rw = float(ref.get("black", sb)), float(ref.get("white", sw))
    ob, ow = sb + a * (rb - sb), sw + a * (rw - sw)
    ob, ow = max(0.0, min(0.25, ob)), max(0.75, min(1.0, ow))
    if ow - ob > 0.5:
        mid = 0.5 + a * 0.06 * (float(ref.get("contrast", 0.2)) - 0.2) * 5   # S-curve hint
        parts.append(f"curves=master='0/{ob:.3f} 0.5/{max(0.35, min(0.65, mid)):.3f} 1/{ow:.3f}'")
    # saturation ratio (reference saturation is HSV mean/255; source likewise approx)
    rs, ss_ = float(ref.get("saturation", 0) or 0), float(stats.get("saturation", 0) or 0)
    if rs > 0.02 and ss_ > 0.02:
        sat = 1 + a * (max(0.6, min(1.6, rs / ss_)) - 1)
        if abs(sat - 1) > 0.02: parts.append(f"eq=saturation={sat:.3f}")
    # warmth: red-blue balance shift
    dw = a * (float(ref.get("warmth", 0) or 0) - float(stats.get("warmth", 0) or 0))
    if abs(dw) > 0.01:
        dw = max(-0.25, min(0.25, dw))
        parts.append(f"colorbalance=rm={dw:.3f}:bm={-dw:.3f}:rh={dw / 2:.3f}:bh={-dw / 2:.3f}")
    # per-channel affine at reduced strength (curves/eq already did the heavy lifting)
    aa = a * 0.6
    ex = []
    for c, ch in enumerate("rgb"):
        k = min(1.6, max(0.6, ref["std"][c] / max(1.0, stats["std"][c])))
        gain = 1 + aa * (k - 1); off = aa * (ref["mean"][c] - k * stats["mean"][c])
        ex.append(f"{ch}='clip(val*{gain:.4f}+{off:.2f},0,255)'")
    parts.append("format=rgb24,lutrgb=" + ":".join(ex) + ",format=yuv420p")
    return ",".join(parts)

def look_filter(name, plan, stats=None):
    """ffmpeg filter for a look. "brand" = the profile's LUT (.cube), falling back to calm.
    "reference" = the reference reel's colour (needs the shot's stats, from source_stats)."""
    if name == "reference":
        return reference_look(plan, stats) if stats else LOOKS["natural"]
    if name == "brand":
        lut = brand(plan).get("lut", "")
        if lut:
            if not os.path.isabs(lut): lut = os.path.join(os.path.dirname(os.path.abspath(plan["profile"])), lut)
            if os.path.exists(lut): return f"lut3d=file='{lut}':interp=tetrahedral"
        name = "calm"
    return LOOKS.get(name, LOOKS["calm"])

def has_audio(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path])
    return bool(r.stdout.strip())
