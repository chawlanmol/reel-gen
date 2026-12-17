"""Shared helpers for reel-gen: probing, filters, brand profile, beat grid, cache keys."""
import json, math, os, subprocess, hashlib, functools

# Homebrew's ffmpeg-full (keg-only) has zscale/libplacebo for true HDR tone-mapping: every script's
# "ffmpeg"/"ffprobe" call (they all inherit this PATH) uses it when it is installed.
for _d in ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"):
    if os.path.exists(os.path.join(_d, "ffmpeg")) and _d not in os.environ.get("PATH", "").split(":"):
        os.environ["PATH"] = _d + ":" + os.environ.get("PATH", ""); break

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
LOOK_NAMES = list(LOOKS) + ["reference", "lut:film-warm", "lut:teal-orange", "lut:cafe-mocha", "lut:bleach"]
MOTIONS = ("push-in", "push-out", "static", "pan-left", "pan-right")
# transition name -> (xfade name, default seconds). "cut" = hard cut on the beat.
TRANSITIONS = {
    "cut": (None, 0), "dissolve": ("fade", 0.35), "flash": ("fadewhite", 0.25), "dip": ("fadeblack", 0.3),
    "slide-left": ("slideleft", 0.25), "slide-right": ("slideright", 0.25), "zoom": ("zoomin", 0.3),
    "blur": ("hblur", 0.3),
    "zoom-blur": (None, 0.3),          # baked into the two shots by fx.py (zoom ramp + radial blur), joined by a cut
    "whip-left": (None, 0.25), "whip-right": (None, 0.25),   # whip pans: baked by fx.py (slide + motion blur), joined by a cut
    "whip-up": (None, 0.25), "whip-down": (None, 0.25),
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

def canvas_filter(info, cw, ch, fx=0.5, fy=0.5, pix="yuv420p"):
    """Scale a video/photo to cover the canvas (tone-mapping HDR on the way) and crop around focus fx/fy.
    pix: the working pixel format (yuv420p for drafts, a 10-bit one for 4K: see quality())."""
    sw, sh = cover_dims(info["width"], info["height"], cw, ch)
    x, y = round((sw - cw) * fx), round((sh - ch) * fy)
    if info.get("hdr") and not has_zscale():
        # no zscale in this ffmpeg: approximate HLG/PQ -> SDR (brew install ffmpeg-full for true tone-mapping)
        scale = (f"scale={sw}:{sh}:flags=lanczos:in_color_matrix=bt2020:out_color_matrix=bt709,format={pix},"
                 f"eq=contrast=1.06:saturation=1.12:gamma=0.96")
    elif info.get("hdr"):
        # HLG/PQ -> linear light -> BT.709 primaries -> tone-mapped (hable keeps highlight detail and colour)
        # -> BT.709 gamma. Scaling happens in linear light, so edges don't darken.
        scale = (f"zscale=w={sw}:h={sh}:filter=lanczos:t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
                 f"tonemap=hable:desat=0:peak=4,zscale=t=bt709:m=bt709:r=tv,format={pix}")
    else:
        scale = f"scale={sw}:{sh}:flags=lanczos,format={pix}"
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
    parts = [extra, json.dumps(s.get("ramp") or "", sort_keys=True), json.dumps(s.get("effect") or [], sort_keys=True), str(s.get("motion_amount", "")), os.path.basename(s["file"]), f"{float(s.get('in', 0)):.3f}", f"{float(s.get('speed', 1)):.3f}",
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

@functools.lru_cache(None)
def _profile(path):
    return load(path) if path and os.path.exists(path) else {}

def brand(plan):
    """The brand profile named in plan["profile"] (brand-profile.json), or {}."""
    return _profile(plan.get("profile", ""))

def preset(plan):
    b = brand(plan)
    return b.get("presets", {}).get(plan.get("preset") or b.get("default_preset", ""), {})

def is4k(plan):
    return str(plan.get("quality", "draft")).lower() in ("4k", "uhd", "2160p")

def dims(plan):
    """(out_w, out_h, canvas, interp_canvas) for the profile's aspect ratio and the plan's quality.
    draft: 1080 wide, the canvas a third bigger (room for moves and crops).
    4k: 2160 wide; the canvas only 10% bigger, since iPhone 4K is 2160 wide and more would only upscale."""
    w, h = ASPECTS.get(brand(plan).get("aspect", "9:16"), (OUT_W, OUT_H))
    ev = lambda x: int(x) // 2 * 2
    if is4k(plan):
        w, h = w * 2, h * 2
        return w, h, (ev(w * 1.1), ev(h * 1.1)), (ev(w * 1.1), ev(h * 1.1))
    return w, h, (ev(w * 4 / 3), ev(h * 4 / 3)), (ev(w * 1.1), ev(h * 1.1))

def quality(plan):
    """Working pixel format, shot-clip encoder and extension, final-encoder arguments.
    draft: 8-bit H.264 everywhere (fast). 4k: 10-bit 4:2:2 ProRes shot clips (hardware, no generation loss),
    final 10-bit HEVC through VideoToolbox (Instagram takes HEVC; tagged hvc1 so Apple devices play it)."""
    if is4k(plan):
        pix = "yuv422p10le"
        enc = ["-c:v", "prores_videotoolbox", "-profile:v", "standard", "-pix_fmt", "p210le"] \
            if has_encoder("prores_videotoolbox") else ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le"]
        final = ["-c:v", "hevc_videotoolbox", "-profile:v", "main10", "-pix_fmt", "p010le", "-b:v", "60M",
                 "-maxrate", "80M", "-tag:v", "hvc1", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"] \
            if has_encoder("hevc_videotoolbox") else ["-c:v", "libx265", "-preset", "medium", "-crf", "16",
                 "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1"]
        return dict(pix=pix, rgb="rgb48le", enc=enc, ext=".mov", final=final, deep=True)
    return dict(pix="yuv420p", rgb="rgb24", enc=["-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p"],
                ext=".mp4", final=["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p"], deep=False)

@functools.lru_cache(None)
def has_encoder(name):
    return f" {name} " in run(["ffmpeg", "-hide_banner", "-encoders"]).stdout

def source_stats(src, t, info, fx=0.5, fy=0.5):
    """Per-channel RGB mean/std of one frame of a shot (as it will be framed), cached on disk."""
    key = hashlib.md5(f"{src}|{os.path.getsize(src)}|{t:.2f}|{fx:.3f}|{fy:.3f}".encode()).hexdigest()[:16]
    p = os.path.join(os.path.expanduser("~/.cache/reel-gen-stats"), key + ".json")
    if os.path.exists(p): return load(p)
    import numpy as np
    w, h = 180, 320
    ss = [] if info.get("photo") else ["-ss", f"{max(0.0, t):.3f}"]
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error"] + ss + ["-i", src, "-frames:v", "1", "-vf",
                        canvas_filter(info, w * 2, h * 2, fx, fy) + f",scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True)
    x = np.frombuffer(r.stdout, np.uint8).reshape(-1, 3).astype(np.float32) if len(r.stdout) == w * h * 3 else None
    st = dict(mean=[128.0] * 3, std=[50.0] * 3) if x is None else dict(mean=[float(v) for v in x.mean(0)], std=[float(v) for v in x.std(0)])
    os.makedirs(os.path.dirname(p), exist_ok=True); save(st, p)
    return st

def reference_look(plan, stats, pix="yuv420p"):
    """The reference's colour on this shot: each RGB channel moved toward the reference's mean and spread
    (plan look_strength, default 0.7, so the shot keeps some of its own life)."""
    ref = plan.get("reference_look") or {}
    if not ref.get("mean"): return LOOKS["natural"]
    a = float(plan.get("look_strength", 0.7))
    deep = "10" in pix
    ex = []
    for c, ch in enumerate("rgb"):
        k = min(1.6, max(0.6, ref["std"][c] / max(1.0, stats["std"][c])))
        gain = 1 + a * (k - 1); off = a * (ref["mean"][c] - k * stats["mean"][c])
        if deep: ex.append(f"{ch}='clip(val*{gain:.4f}+{off * 257:.1f},0,65535)'")
        else: ex.append(f"{ch}='clip(val*{gain:.4f}+{off:.2f},0,255)'")
    return f"format={'rgb48le' if deep else 'rgb24'},lutrgb=" + ":".join(ex) + f",format={pix}"

def look_filter(name, plan, stats=None, pix="yuv420p"):
    """ffmpeg filter for a look. "brand" = the profile's LUT (.cube), falling back to calm.
    "reference" = the reference reel's colour (needs the shot's stats, from source_stats).
    "lut:<name>" = one of the bundled film LUTs (cine.LUTS) or a path to a .cube file."""
    if str(name).startswith("lut:"):
        import cine
        return cine.lut_filter(name[4:]) or LOOKS["calm"]
    if name == "reference":
        return reference_look(plan, stats, pix) if stats else LOOKS["natural"]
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
