"""SEO keywords burned into the reel as near-invisible text, so Instagram's text reading has words for what the
reel is about (place, area, city, drink) while a viewer doesn't notice them.

Where: a strip at the very bottom of the frame (y ~1795-1880 of 1920). On a phone, Instagram draws the username,
caption and audio name over that strip on a dark gradient, and the profile grid's 3:4 crop (y 240-1680) cuts it
off, so it shows neither in the feed nor on the grid. How faint: `opacity` (white letters with a dark rim, both at
that strength, so they read on light and dark footage alike). `check` OCRs the finished reel's strip to prove a
machine still reads the words; nothing guarantees Instagram uses them.

  seo.py set   PLAN --keywords "jayanagar cafe, bangalore cafes, christmas cafe bangalore"   # writes plan["seo"]
  seo.py check VIDEO --plan PLAN [--frames 8]                                                # OCR read-back
assemble.py draws plan["seo"] for the whole reel.
"""
import argparse, json, os, re, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from title import font_file

DEFAULT = {"opacity": 0.4, "size": 26, "font": "poppins:600", "box": [0.03, 0.935, 0.78, 0.045]}

def spec(plan, profile=None):
    """plan['seo'] with the brand profile's seo defaults filled in."""
    s = dict(DEFAULT)
    s.update((profile or {}).get("seo") or {})
    s.update(plan.get("seo") or {})
    return s

def lines(words, font, width):
    """Keywords joined with ' · ', wrapped to the strip's width."""
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    out, cur = [], ""
    for w in words:
        nxt = f"{cur} · {w}" if cur else w
        if cur and probe.textlength(nxt, font=font) > width: out.append(cur); cur = w
        else: cur = nxt
    if cur: out.append(cur)
    return out

def image(s, W=1080, H=1920):
    words = [w.strip() for w in s.get("keywords") or [] if w.strip()]
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not words: return im
    x, y, w, h = s["box"]
    size = int(s["size"] * W / 1080); font = ImageFont.truetype(font_file(s["font"]), size)
    ls = lines(words, font, w * W)
    while len(ls) * size * 1.2 > h * H and size > 14:          # shrink to fit the strip rather than grow out of it
        size -= 2; font = ImageFont.truetype(font_file(s["font"]), size); ls = lines(words, font, w * W)
    m = Image.new("L", (W, H), 0); d = ImageDraw.Draw(m)
    for i, ln in enumerate(ls): d.text((x * W, y * H + i * size * 1.2), ln, font=font, fill=255)
    a = float(s["opacity"])
    rim = m.filter(ImageFilter.MaxFilter(3)).point(lambda v: int(v * a * 0.8))
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255)); dark.putalpha(rim)
    lit = Image.new("RGBA", (W, H), (255, 255, 255, 255)); lit.putalpha(m.point(lambda v: int(v * a)))
    return Image.alpha_composite(Image.alpha_composite(im, dark), lit)

def norm(t): return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()

def check(video, s, frames=8):
    """OCR the strip on `frames` frames spread over the reel; returns {keyword: share of frames it was read on}."""
    import ocr
    if not ocr.AVAILABLE: sys.exit("Apple Vision isn't available (run ./setup.sh on a Mac)")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout)
    x, y, w, h = s["box"]
    words = [w_.strip() for w_ in s["keywords"] if w_.strip()]
    hits = {k: 0 for k in words}
    for t in np.linspace(0.3, dur - 0.3, frames):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=1080:1920",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3)
        y0, y1 = int((y - 0.01) * 1920), min(1920, int((y + h + 0.01) * 1920))
        read = norm(" ".join(r["text"] for r in ocr.ocr(fr[y0:y1, : int((x + w + 0.02) * 1080)])))
        for k in words:
            if norm(k) in read: hits[k] += 1
    return {k: v / frames for k, v in hits.items()}

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("set"); a1.add_argument("plan"); a1.add_argument("--keywords", required=True)
    a1.add_argument("--opacity", type=float); a1.add_argument("--size", type=int)
    a2 = sub.add_parser("check"); a2.add_argument("video"); a2.add_argument("--plan", required=True)
    a2.add_argument("--frames", type=int, default=8)
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    if a.cmd == "set":
        s = plan.get("seo") or {}
        s["keywords"] = [k.strip() for k in a.keywords.split(",") if k.strip()]
        if a.opacity is not None: s["opacity"] = a.opacity
        if a.size is not None: s["size"] = a.size
        plan["seo"] = s
        json.dump(plan, open(a.plan, "w"), indent=1)
        print(f"seo keywords set ({len(s['keywords'])}): {', '.join(s['keywords'])}")
        print("caption line:", "[" + ", ".join(s["keywords"]) + "]")
    else:
        prof = json.load(open(plan["profile"])) if plan.get("profile") and os.path.exists(plan["profile"]) else {}
        s = spec(plan, prof)
        if not s.get("keywords"): sys.exit("plan has no seo keywords (seo.py set PLAN --keywords ...)")
        res = check(a.video, s, a.frames)
        for k, v in res.items(): print(f"  {'OK ' if v >= 0.5 else 'LOW'} {v:4.0%}  {k}")
        ok = sum(v >= 0.5 for v in res.values())
        print(f"{ok}/{len(res)} keywords read on at least half the frames")
        sys.exit(0 if ok == len(res) else 1)

if __name__ == "__main__":
    main()
