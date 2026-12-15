#!/usr/bin/env python3
"""Join the rendered shots (hard cuts on the beat, or xfade transitions that start on the beat),
lay the title over the whole reel, and write the final 9:16 MP4 plus a contact sheet to check it.

usage: assemble.py plan.json --work WORK --out final.mp4 [--audio song.m4a --audio-start 0] [--check check.jpg]
The file is silent unless --audio is given (only use audio the user owns or that is royalty-free;
trending songs are added inside Instagram with "Use audio").
"""
import argparse, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from common import FPS, load, run

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan"); ap.add_argument("--work", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--audio"); ap.add_argument("--audio-start", type=float, default=0.0)
    ap.add_argument("--check")
    a = ap.parse_args()
    plan = load(a.plan); man = load(os.path.join(a.work, "manifest.json"))
    shots = man["shots"]
    title = plan.get("title") or {}
    inputs, fc = [], []
    for i, s in enumerate(shots):
        inputs += ["-i", s["path"]]
        fc.append(f"[{i}:v]settb=AVTB,fps={FPS},format=yuv420p,setsar=1[v{i}]")
    acc, acc_len = "v0", shots[0]["n"] + shots[0]["tail"]
    for i in range(1, len(shots)):
        prev, cur = shots[i - 1], shots[i]
        out = f"a{i}"
        if prev["xfade"] and prev["tail"]:
            off = (acc_len - prev["tail"]) / FPS
            fc.append(f"[{acc}][v{i}]xfade=transition={prev['xfade']}:duration={prev['tail'] / FPS:.4f}:offset={off:.4f}[{out}]")
            acc_len = acc_len - prev["tail"] + cur["n"] + cur["tail"]
        else:
            fc.append(f"[{acc}][v{i}]concat=n=2:v=1:a=0[{out}]")
            acc_len += cur["n"] + cur["tail"]
        acc = out
    vout = acc
    tmpdir = tempfile.mkdtemp()
    if title.get("line1") or title.get("line2"):
        import title as T
        png = os.path.join(tmpdir, "title.png")
        T.make(title.get("line1", ""), title.get("line2", ""), title.get("pos", "top")).save(png)
        k = len(shots)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", png]
        fc.append(f"[{vout}][{k}:v]overlay=0:0:shortest=1:format=auto,format=yuv420p[vt]")
        vout = "vt"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"] + inputs
    maps = ["-map", f"[{vout}]"]
    if a.audio:
        ai = inputs.count("-i")            # index of the audio input
        cmd += ["-ss", f"{a.audio_start:.3f}", "-i", a.audio]
        maps += ["-map", f"{ai}:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        maps += ["-an"]
    tmp_out = a.out[:-4] + "_tmp.mp4"
    cmd += ["-filter_complex", ";".join(fc)] + maps + ["-frames:v", str(man["frames"]), "-r", str(FPS), "-c:v", "libx264",
            "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp_out]
    r = run(cmd)
    if r.returncode != 0:
        print("FAILED:", r.stderr[-1500:]); sys.exit(1)
    os.replace(tmp_out, a.out)
    print(f"wrote {a.out}: {man['frames'] / FPS:.2f}s, {man['frames']} frames, {len(shots)} shots")
    if a.check:
        from PIL import Image, ImageDraw
        tw, th, cols = 180, 320, 6
        rows = (len(shots) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (tw + 8) + 8, rows * (th + 30) + 8), (22, 22, 22)); d = ImageDraw.Draw(sheet)
        for i, s in enumerate(shots):
            t = (s["start"] + s["n"] / 2) / FPS
            p = os.path.join(tmpdir, f"c{i}.jpg")
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", a.out, "-frames:v", "1", "-vf", f"scale={tw}:{th}", p])
            x, y = 8 + (i % cols) * (tw + 8), 8 + (i // cols) * (th + 30)
            d.text((x, y), f"{i + 1} {s['label'][:20]} @{t:.1f}s", fill=(255, 215, 150))
            if os.path.exists(p): sheet.paste(Image.open(p), (x, y + 20))
        sheet.save(a.check, quality=85); print("check sheet", a.check)

if __name__ == "__main__":
    main()
