#!/usr/bin/env python3
"""Title overlay (1080x1920 transparent PNG) in the reel's on-screen style.

Line 1: bold sans capitals, white. Line 2: script, gold gradient. A soft dark gradient sits behind them.
Text stays inside the 3:4 crop Instagram shows on the profile grid (y 240-1680).

usage: title.py --line1 "BELAKU COFFEE, JAYANAGAR" --line2 "light, coffee and Christmas" --pos top \
                --out title.png [--preview frame.jpg --preview-out mock.jpg]
"""
import argparse, glob, os, subprocess, tarfile, tempfile
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920
FONT_DIR = os.path.expanduser("~/.cache/reel-gen-fonts")

def fontsource(pkg, pattern, out_name):
    """Fetch a Google font from npm (@fontsource) and convert woff2 to ttf. GitHub raw is often blocked; npm works."""
    out = os.path.join(FONT_DIR, out_name)
    if os.path.exists(out): return out
    os.makedirs(FONT_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["npm", "pack", f"@fontsource/{pkg}", "--silent"], cwd=tmp, capture_output=True, check=True)
        tgz = glob.glob(os.path.join(tmp, "*.tgz"))[0]
        with tarfile.open(tgz) as t: t.extractall(tmp)
        src = [p for p in glob.glob(os.path.join(tmp, "package", "files", pattern)) if "-ext-" not in p][0]
        from fontTools.ttLib import TTFont
        f = TTFont(src); f.flavor = None; f.save(out)
    return out

def font_file(spec):
    """'poppins:700' or 'poppins:700italic' -> ttf path (fetched from npm @fontsource once). A path to a .ttf/.otf
    is used as is."""
    if os.path.exists(spec): return spec
    pkg, _, weight = spec.partition(":")
    style = "italic" if weight.endswith("italic") else "normal"
    weight = weight.replace("italic", "") or "400"
    return fontsource(pkg, f"*latin-{weight}-{style}.woff2", f"{pkg}-{weight}{'' if style == 'normal' else 'i'}.ttf")

def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def make(line1, line2, pos="top", W=W, H=H, style=None):
    """Title overlay. style = the brand profile's "title" block (fonts, colours); defaults match the house style."""
    st = style or {}
    bold_p, script_p = font_file(st.get("font1", "poppins:700")), font_file(st.get("font2", "great-vibes:400"))
    c1 = hexrgb(st.get("color1", "#FFFFFF"))
    g0, g1 = [hexrgb(c) for c in (st.get("color2") or ["#FFF0BE", "#DEB25C"])]
    k = H / 1920                    # layout was drawn for 1920 high; scale for 4:5 and 1:1
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = Image.new("L", (1, H), 0)
    if pos == "bottom":
        y0 = int(1050 * k)
        for y in range(y0, H): g.putpixel((0, y), int(190 * ((y - y0) / (H - y0)) ** 1.2))
        y1 = int(1330 * k)
    else:
        sh = int(760 * k)
        for y in range(sh): g.putpixel((0, y), int(150 * (1 - y / sh) ** 1.6))
        y1 = int(300 * k)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 255)); shade.putalpha(g.resize((W, H))); im = Image.alpha_composite(im, shade)
    size = 66
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    while line1 and probe.textlength(line1, font=ImageFont.truetype(bold_p, size)) > 940 and size > 36: size -= 2
    bold = ImageFont.truetype(bold_p, size)
    ssize = 104
    while line2 and probe.textlength(line2, font=ImageFont.truetype(script_p, ssize)) > 980 and ssize > 60: ssize -= 4
    script = ImageFont.truetype(script_p, ssize)

    def layer(text, font, y, gold):
        nonlocal im
        if not text: return
        x = (W - probe.textlength(text, font=font)) / 2
        m = Image.new("L", (W, H), 0); ImageDraw.Draw(m).text((x, y), text, font=font, fill=255)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh.putalpha(m.point(lambda v: int(v * 0.66)).filter(ImageFilter.GaussianBlur(6)))
        im = Image.alpha_composite(im, sh.transform((W, H), Image.AFFINE, (1, 0, 0, 0, 1, -4)))
        if gold:
            col = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(col); bb = m.getbbox() or (0, y, W, y + 1)
            for yy in range(bb[1], bb[3] + 1):
                k = (yy - bb[1]) / max(1, bb[3] - bb[1])
                d.line([(0, yy), (W, yy)], fill=tuple(int(a + (b - a) * k) for a, b in zip(g0, g1)) + (255,))
        else:
            col = Image.new("RGBA", (W, H), c1 + (255,))
        col.putalpha(m); im = Image.alpha_composite(im, col)

    layer(line1, bold, y1 + (66 - size) // 2, False)
    layer(line2, script, y1 + (88 if line1 else 0), True)
    return im

def text_image(spec, W=W, H=H, upto=None):
    """One on-screen text copied from the reference: spec = {text, box [x,y,w,h] normalised, color, font,
    stroke (outline width as a share of the font size, e.g. 0.06), stroke_color}.
    upto = how many letters are showing (type-on); spaces don't count."""
    font_p = font_file(spec.get("font", "poppins:700"))
    text = spec["text"]
    if upto is not None:
        shown, n = "", 0
        for ch in text:
            if ch.isalnum(): n += 1
            if n > upto: break
            shown += ch
        text_draw = shown
    else:
        text_draw = text
    x, y, w, h = spec["box"]
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    trk = float(spec.get("tracking", 0))                 # extra space between letters, as a share of the font size
    def length(t, f, sz): return probe.textlength(t, font=f) + trk * sz * max(0, len(t) - 1)
    size = max(12, int(h * H * float(spec.get("scale", 1.15))))
    while size > 12 and length(text, ImageFont.truetype(font_p, size), size) > max(w * W * 1.05, 0.2 * W): size -= 2
    font = ImageFont.truetype(font_p, size)
    full = length(text, font, size)
    x0 = (x + w / 2) * W - full / 2                      # laid out for the whole text, so letters don't shift as they type on
    y0 = (y + h / 2) * H - size * 0.62
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    m = Image.new("L", (W, H), 0); dm = ImageDraw.Draw(m)
    if trk:
        cx = x0
        for ch in text_draw:
            dm.text((cx, y0), ch, font=font, fill=255); cx += probe.textlength(ch, font=font) + trk * size
    else:
        dm.text((x0, y0), text_draw, font=font, fill=255)
    rgb = hexrgb(spec.get("color", "#FFFFFF"))
    sw = int(round(float(spec.get("stroke", 0)) * size))
    if sw > 0:                  # outlined lettering (sticker/caption style): the outline is the edge, no shadow or halo
        ms = Image.new("L", (W, H), 0); ds = ImageDraw.Draw(ms)
        if trk:
            cx = x0
            for ch in text_draw:
                ds.text((cx, y0), ch, font=font, fill=255, stroke_width=sw, stroke_fill=255)
                cx += probe.textlength(ch, font=font) + trk * size
        else:
            ds.text((x0, y0), text_draw, font=font, fill=255, stroke_width=sw, stroke_fill=255)
        out = Image.new("RGBA", (W, H), hexrgb(spec.get("stroke_color", "#000000")) + (0,)); out.putalpha(ms)
        im = Image.alpha_composite(im, out)
    elif sum(rgb) < 3 * 110:      # dark lettering: a soft light halo keeps it readable over busy or dark picture
        halo = m.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(255, int(v * 1.6)))
        sh = Image.new("RGBA", (W, H), (255, 255, 255, 0)); sh.putalpha(halo.point(lambda v: int(v * 0.75)))
        im = Image.alpha_composite(im, sh)
    else:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh.putalpha(m.point(lambda v: int(v * 0.5)).filter(ImageFilter.GaussianBlur(5)))
        im = Image.alpha_composite(im, sh.transform((W, H), Image.AFFINE, (1, 0, 0, 0, 1, -3)))
    col = Image.new("RGBA", (W, H), hexrgb(spec.get("color", "#FFFFFF")) + (255,)); col.putalpha(m)
    return Image.alpha_composite(im, col)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--line1", default=""); ap.add_argument("--line2", default="")
    ap.add_argument("--pos", default="top", choices=["top", "bottom"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview"); ap.add_argument("--preview-out")
    a = ap.parse_args()
    ov = make(a.line1, a.line2, a.pos); ov.save(a.out)
    if a.preview and a.preview_out:
        bg = Image.open(a.preview).convert("RGBA").resize((W, H))
        Image.alpha_composite(bg, ov).convert("RGB").resize((540, 960), Image.LANCZOS).save(a.preview_out, quality=86)
    print("title written", a.out)

if __name__ == "__main__":
    main()
