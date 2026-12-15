"""Shared helpers for reel-gen: probing, filters, beat grid, cache keys."""
import json, math, os, subprocess, hashlib

FPS = 30
OUT_W, OUT_H = 1080, 1920          # final 9:16 frame
CANVAS = (1440, 2560)              # working canvas (headroom for push-ins and pans)
CANVAS_INTERP = (1188, 2112)       # smaller canvas when frames are interpolated (much faster)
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
MOTIONS = ("push-in", "push-out", "static", "pan-left", "pan-right")
# transition name -> (xfade name, default seconds). "cut" = hard cut on the beat.
TRANSITIONS = {
    "cut": (None, 0), "dissolve": ("fade", 0.35), "flash": ("fadewhite", 0.25), "dip": ("fadeblack", 0.3),
    "slide-left": ("slideleft", 0.25), "slide-right": ("slideright", 0.25), "zoom": ("zoomin", 0.3),
    "blur": ("hblur", 0.3),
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
        scale = (f"zscale=w={sw}:h={sh}:filter=lanczos:t=linear:npl=340,format=gbrpf32le,zscale=p=bt709,"
                 f"tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    else:
        scale = f"scale={sw}:{sh}:flags=lanczos,format=yuv420p"
    return f"{scale},crop={cw}:{ch}:{x}:{y}"

def motion_filter(motion, dur, amount=0.04):
    """From the canvas to the 1080x1920 frame, with a slow move over the shot."""
    D = max(dur, 1 / FPS)
    if motion == "static":
        return f"scale={OUT_W}:{OUT_H}:flags=bicubic,setsar=1"
    if motion in ("pan-left", "pan-right"):
        pw, ph = int(OUT_W * 1.10) // 2 * 2, int(OUT_H * 1.10) // 2 * 2
        xe = f"(iw-ow)*(t/{D:.4f})" if motion == "pan-right" else f"(iw-ow)*(1-t/{D:.4f})"
        return f"scale={pw}:{ph}:flags=bicubic,crop={OUT_W}:{OUT_H}:x='{xe}':y=(ih-oh)/2,setsar=1"
    z = f"(1+{amount}*t/{D:.4f})" if motion != "push-out" else f"(1+{amount}*(1-t/{D:.4f}))"
    return (f"scale=w='trunc({OUT_W}*{z}/2)*2':h='trunc({OUT_H}*{z}/2)*2':eval=frame:flags=bicubic,"
            f"crop={OUT_W}:{OUT_H},setsar=1")

def kept(plan):
    return [s for s in plan["shots"] if s.get("keep", True)]

def grid(plan):
    """Frame-exact beat grid. Each kept shot gets n frames (its beats) and a tail for the transition after it."""
    beat, fps = float(plan.get("beat", 0.857)), int(plan.get("fps", FPS))
    shots, t, out = kept(plan), 0.0, []
    for i, s in enumerate(shots):
        f0 = round(t * fps); t += float(s.get("beats", 1)) * beat; f1 = round(t * fps)
        tr = s.get("transition", "cut") if i < len(shots) - 1 else "cut"
        xf, dflt = TRANSITIONS.get(tr, (None, 0))
        tdur = float(s.get("tdur", dflt)) if xf else 0.0
        tail = round(tdur * fps) if xf else 0
        tail = min(tail, max(0, (f1 - f0) - 2))
        out.append(dict(shot=s, index=i, start=f0, n=f1 - f0, tail=tail, xfade=xf if tail else None))
    return out

def cache_key(s, n, tail):
    parts = [os.path.basename(s["file"]), f"{float(s.get('in', 0)):.3f}", f"{float(s.get('speed', 1)):.3f}",
             str(n), str(tail), s.get("motion", "push-in"), s.get("look", "calm"),
             f"{float(s.get('fx', 0.5)):.3f}", f"{float(s.get('fy', 0.5)):.3f}", str(os.path.getsize(s["file"]))]
    return hashlib.md5("|".join(parts).encode()).hexdigest()[:14]

def load(path):
    with open(path) as f: return json.load(f)

def save(obj, path):
    with open(path, "w") as f: json.dump(obj, f, indent=1)
