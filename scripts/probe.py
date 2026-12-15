#!/usr/bin/env python3
"""Probe raw clips/photos, drop exact duplicates, and draw labelled contact sheets to look at.

usage: probe.py --work WORK file_or_dir [file_or_dir ...]
writes WORK/clips.json and WORK/sheets/sheet_N.jpg (4 clips per sheet)
"""
import argparse, hashlib, os, string, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from common import probe, canvas_filter, run, save, PHOTO_EXT, HWDEC

VIDEO_EXT = (".mov", ".mp4", ".m4v", ".mkv", ".avi", ".webm")
RAW_PHOTO_EXT = (".heic", ".heif")

def upright_photo(path, work):
    """Photos as upright JPEGs: HEIC converted (macOS sips) and the EXIF rotation applied,
    since ffmpeg ignores it. Originals are untouched; copies go to WORK/photos/."""
    from PIL import Image, ImageOps
    out = os.path.join(work, "photos", os.path.splitext(os.path.basename(path))[0] + ".jpg")
    if os.path.exists(out): return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    src = path
    if path.lower().endswith(RAW_PHOTO_EXT):
        r = run(["sips", "-s", "format", "jpeg", path, "--out", out])
        if r.returncode or not os.path.exists(out): print("can't read", path, "(convert it to JPEG)"); return None
        src = out
    with Image.open(src) as im:
        if im.getexif().get(0x0112, 1) == 1 and src == path: return path
        ImageOps.exif_transpose(im).convert("RGB").save(out, quality=95)
    return out

def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""): h.update(chunk)
    return h.hexdigest()

def letters(i):
    s = ""
    i += 1
    while i: i, r = divmod(i - 1, 26); s = string.ascii_uppercase[r] + s
    return s

def font(size):
    from PIL import ImageFont
    for p in ("/usr/share/fonts/truetype/google-fonts/Poppins-Medium.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("inputs", nargs="+")
    a = ap.parse_args()
    run_probe(a.work, a.inputs)

def run_probe(work, inputs):
    """Probe, dedupe and draw contact sheets; returns the clip list (also saved to WORK/clips.json)."""
    from types import SimpleNamespace
    a = SimpleNamespace(work=work, inputs=inputs)
    os.makedirs(os.path.join(a.work, "sheets"), exist_ok=True)
    files = []
    for p in a.inputs:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in sorted(names) if n.lower().endswith(VIDEO_EXT + PHOTO_EXT + RAW_PHOTO_EXT)]
        elif p.lower().endswith(VIDEO_EXT + PHOTO_EXT + RAW_PHOTO_EXT):
            files.append(p)
    seen, clips, dupes = {}, [], []
    photos_dir = os.path.abspath(os.path.join(a.work, "photos"))
    files = [f for f in files if not os.path.abspath(f).startswith(photos_dir + os.sep)]   # our own copies
    for f in files:
        if f.lower().endswith(PHOTO_EXT + RAW_PHOTO_EXT):
            f = upright_photo(f, a.work)
            if not f: continue
        d = md5(f)
        if d in seen: dupes.append((os.path.basename(f), os.path.basename(seen[d]))); continue
        seen[d] = f
        info = probe(f); info["id"] = letters(len(clips)); info["name"] = os.path.basename(f)
        clips.append(info)
    save(clips, os.path.join(a.work, "clips.json"))

    from PIL import Image, ImageDraw
    tw, th = 216, 384
    jobs = []
    for c in clips:
        if c["photo"]: c["ts"] = [0.0]; continue
        k = 5 if c["duration"] < 4 else 8
        c["ts"] = [round(c["duration"] * (0.03 + 0.94 * i / (k - 1)), 2) for i in range(k)]
        for i, t in enumerate(c["ts"]):
            out = os.path.join(a.work, "sheets", f"{c['id']}_{i}.jpg")
            jobs.append(["ffmpeg", "-nostdin", "-v", "error", "-y"] + HWDEC + ["-ss", str(t), "-i", c["path"], "-frames:v", "1",
                         "-vf", canvas_filter(c, tw, th), "-q:v", "4", out])
    with ThreadPoolExecutor(4) as ex: list(ex.map(run, jobs))
    F = font(16)
    for si in range(0, len(clips), 4):
        group = clips[si:si + 4]; cols = 8
        sheet = Image.new("RGB", (cols * (tw + 8) + 8, len(group) * (th + 34) + 8), (22, 22, 22)); d = ImageDraw.Draw(sheet)
        for r, c in enumerate(group):
            y = 8 + r * (th + 34)
            tag = "photo" if c["photo"] else f"{c['duration']:.2f}s {c['fps']:g}fps{' HDR' if c['hdr'] else ''}"
            d.text((10, y), f"{c['id']}  {c['name']}  {tag}  frames at {', '.join(map(str, c['ts']))}s", font=F, fill=(255, 215, 150))
            for i, t in enumerate(c["ts"]):
                if c["photo"]:
                    im = Image.open(c["path"]).convert("RGB"); im.thumbnail((tw, th)); fr = Image.new("RGB", (tw, th)); fr.paste(im, ((tw - im.width) // 2, (th - im.height) // 2))
                else:
                    p = os.path.join(a.work, "sheets", f"{c['id']}_{i}.jpg")
                    if not os.path.exists(p): continue
                    fr = Image.open(p)
                sheet.paste(fr, (8 + i * (tw + 8), y + 26))
        sheet.save(os.path.join(a.work, "sheets", f"sheet_{si // 4 + 1}.jpg"), quality=82)
    for c in clips:
        length = "photo" if c["photo"] else "%.2fs %gfps" % (c["duration"], c["fps"])
        print("%3s  %-34s %-14s %dx%d%s" % (c["id"], c["name"], length, c["width"], c["height"], "  HDR" if c.get("hdr") else ""))
    for d1, d2 in dupes: print(f"duplicate skipped: {d1} = {d2}")
    print(f"{len(clips)} clips; sheets in {os.path.join(a.work, 'sheets')}")
    return clips

if __name__ == "__main__":
    main()
