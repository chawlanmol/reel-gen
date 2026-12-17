#!/usr/bin/env python3
"""Join the rendered shots (hard cuts on the beat, or xfade transitions that start on the beat),
lay the title over the whole reel, and write the final 9:16 MP4 plus a contact sheet to check it.

usage: assemble.py plan.json --work WORK --out final.mp4 [--music | --audio song.m4a --audio-start 0] [--check check.jpg]

Sound: shots with "audio": "original" keep their own sound (coffee ASMR: grinder, pour), at the
brand profile's original_volume. Music goes in only with --music (the plan's "music": the reference
reel's song, at the offset that puts its beats on the cuts) or --audio FILE. Only put music in a
reel you post if the user owns it or it is royalty-free; trending songs are added inside Instagram
with "Use audio". A --music export is still useful as a private preview to check the beat sync.
"""
import numpy as np
import argparse, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from common import FPS, load, run, brand, dims, probe, has_audio, quality

def audio_graph(plan, shots, first_input, music, music_start, total):
    """Inputs and filters for the sound: original clip audio placed on its shot, plus ducked music."""
    by_id = {s["id"]: s for s in plan["shots"]}
    av = brand(plan).get("audio", {})
    inputs, fc, origs, k = [], [], [], first_input
    for m in shots:
        s = by_id.get(m["id"], {})
        if s.get("audio") != "original" or s.get("ramp"): continue     # a speed-ramped shot's sound can't follow it
        info = probe(s["file"])
        if info["photo"] or not has_audio(s["file"]): continue
        sp = float(s.get("speed", 1.0)); D = (m["n"] + m["tail"]) / FPS; dur = m["n"] / FPS + 0.08
        start = float(s.get("in", 0))
        if start + D * sp > info["duration"] + 0.02: start = max(0.0, info["duration"] - D * sp - 0.02)  # as render.py
        inputs += ["-ss", f"{start:.3f}", "-t", f"{dur * sp + 0.2:.3f}", "-i", s["file"]]
        ms = round(m["start"] / FPS * 1000)
        fc.append(f"[{k}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,atempo={sp:.4f},atrim=0:{dur:.3f},"
                  f"afade=t=in:d=0.03,afade=t=out:st={max(0, dur - 0.08):.3f}:d=0.08,adelay={ms}:all=1,"
                  f"volume={float(av.get('original_volume', 1.0)):.2f}[o{len(origs)}]")
        origs.append(f"[o{len(origs)}]"); k += 1
    parts = []
    if origs:   # a silent track from 0 to the end anchors the mix, so every sound sits exactly on its shot
        fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total:.3f}[base]")
        fc.append(f"[base]{''.join(origs)}amix=inputs={len(origs) + 1}:normalize=0:duration=first[orig]")
    if music:
        inputs += ["-ss", f"{music_start:.3f}", "-i", music]
        fc.append(f"[{k}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,volume={float(av.get('music_volume', 0.8)):.2f}[mus]")
        if origs and av.get("duck", True):
            fc += ["[orig]asplit[o_a][o_b]", "[mus][o_b]sidechaincompress=threshold=0.04:ratio=6:attack=15:release=350[mduck]",
                   "[mduck][o_a]amix=inputs=2:normalize=0[mix]"]
        elif origs: fc.append("[mus][orig]amix=inputs=2:normalize=0[mix]")
        else: fc.append("[mus]anull[mix]")
        parts = ["mix"]
    elif origs: parts = ["orig"]
    if not parts: return [], [], None
    fc.append(f"[{parts[0]}]apad,atrim=0:{total:.3f},afade=t=out:st={max(0, total - 0.4):.3f}:d=0.4[aout]")
    return inputs, fc, "aout"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan"); ap.add_argument("--work", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--music", action="store_true", help="mix in the plan's music (reference song) too")
    ap.add_argument("--audio"); ap.add_argument("--audio-start", type=float, default=0.0)
    ap.add_argument("--check")
    ap.add_argument("--master", help="also write a ProRes 422 HQ master (.mov) for further editing")
    a = ap.parse_args()
    plan = load(a.plan); man = load(os.path.join(a.work, "manifest.json"))
    shots = man["shots"]
    title = plan.get("title") or {}
    Q = quality(plan); PIX = Q["pix"]
    inputs, fc = [], []
    for i, s in enumerate(shots):
        inputs += ["-i", s["path"]]
        fc.append(f"[{i}:v]fps={FPS},settb=1/{FPS},format={PIX},setsar=1[v{i}]")
    acc, acc_len = "v0", shots[0]["n"] + shots[0]["tail"]
    for i in range(1, len(shots)):
        prev, cur = shots[i - 1], shots[i]
        out = f"a{i}"
        if prev["xfade"] and prev["tail"]:
            off = (acc_len - prev["tail"]) / FPS
            fc.append(f"[{acc}][v{i}]xfade=transition={prev['xfade']}:duration={prev['tail'] / FPS:.4f}:offset={off:.4f}[{out}]")
            acc_len = acc_len - prev["tail"] + cur["n"] + cur["tail"]
        else:
            fc.append(f"[{acc}][v{i}]concat=n=2:v=1:a=0,settb=1/{FPS}[{out}]")
            acc_len += cur["n"] + cur["tail"]
        acc = out
    vout = acc
    tmpdir = tempfile.mkdtemp()

    def overlay(im, name, en=""):
        """Lay a transparent PIL image over the reel. Cropped to what it draws and decoded once (looped in
        memory): a full-frame 4K PNG re-read every frame made overlays the slowest part of a 4K render."""
        nonlocal vout
        bb = im.getbbox()
        if not bb: return
        x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
        x1, y1 = min(im.width, x0 + (bb[2] - x0 + 1) // 2 * 2), min(im.height, y0 + (bb[3] - y0 + 1) // 2 * 2)
        png = os.path.join(tmpdir, name + ".png"); im.crop((x0, y0, x1, y1)).save(png)
        idx = inputs.count("-i"); inputs.extend(["-i", png])
        fc.append(f"[{idx}:v]format=rgba,loop=loop=-1:size=1:start=0,setpts=N/{FPS}/TB[i_{name}]")
        fc.append(f"[{vout}][i_{name}]overlay={x0}:{y0}:shortest=1:format=auto{en}[o_{name}]")
        vout = f"o_{name}"
    # the reel-wide finish (film LUT, halation, bloom, vignette, grain): after the shots, under the text
    import cine
    if cine.finish_spec(plan):
        W, H = dims(plan)[:2]
        ffc, _ = cine.finish_chain(plan, W, H, PIX, vout, "vfin")
        fc += ffc; vout = "vfin"
    if title.get("line1") or title.get("line2"):
        import title as T
        W, H = dims(plan)[:2]
        im = T.make(title.get("line1", ""), title.get("line2", ""), title.get("pos", "top"), W, H, brand(plan).get("title"))
        # title.start (seconds): hold the title back, e.g. while an opening shot reveals the name itself
        en = f":enable='gte(t,{float(title['start']):.3f})'" if float(title.get("start") or 0) > 0 else ""
        overlay(im, "title", en)
    # on-screen texts copied from the reference: shown, or typed on letter by letter on their ticks
    for j, tx in enumerate(plan.get("texts") or []):
        import title as T
        W, H = dims(plan)[:2]
        st, en = float(tx["start"]), float(tx["end"])
        n = sum(ch.isalnum() for ch in tx["text"])
        steps = [(st, en, None)]
        if tx.get("anim") == "word-on":
            # kinetic caption: one word more on each tick (or evenly over the first half of its time)
            words = tx["text"].split()
            tk = [float(x) for x in tx.get("ticks") or []] or [st + (en - st) * 0.5 * i / max(1, len(words)) for i in range(len(words))]
            cnt, ends = 0, []
            for w_ in words: cnt += sum(ch.isalnum() for ch in w_); ends.append(cnt)
            m = min(len(tk), len(ends))
            if m < len(ends): ends = ends[:m - 1] + [ends[-1]] if m else [ends[-1]]
            steps = [(tk[k], tk[k + 1] if k + 1 < len(ends) else en, ends[k]) for k in range(len(ends))]
        elif tx.get("anim") == "type-on" and tx.get("ticks"):
            tk = [float(x) for x in tx["ticks"]]
            per = np.array_split(np.arange(n), len(tk)) if n >= len(tk) else [np.array([i]) for i in range(n)]
            ends = [int(p[-1]) + 1 for p in per if len(p)]
            steps = [(tk[k], tk[k + 1] if k + 1 < len(ends) else en, ends[k]) for k in range(len(ends))]
        for k, (a0, a1, upto) in enumerate(steps):
            overlay(T.text_image(tx, W, H, upto), f"tx{j}_{k}", f":enable='between(t,{a0:.3f},{a1 - 0.001:.3f})'")
    # SEO keywords: faint text in the strip Instagram's caption UI covers, the whole reel (seo.py)
    if (plan.get("seo") or {}).get("keywords"):
        import seo
        W, H = dims(plan)[:2]
        overlay(seo.image(seo.spec(plan, brand(plan)), W, H), "seo")
    fc.append(f"[{vout}]format={PIX}[vdone]"); vout = "vdone"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"] + inputs
    maps = ["-map", f"[{vout}]"]
    mu = plan.get("music") or {}
    music, mstart = (a.audio, a.audio_start) if a.audio else \
                    ((mu.get("file"), float(mu.get("start", 0))) if a.music and mu.get("file") else (None, 0))
    ain, afc, aout = audio_graph(plan, shots, inputs.count("-i"), music, mstart, man["frames"] / FPS)
    if aout:
        cmd += ain; fc += afc
        maps += ["-map", f"[{aout}]", "-c:a", "aac", "-b:a", "192k"]
    else:
        maps += ["-an"]
    tmp_out = a.out[:-4] + "_tmp.mp4"
    outs = []
    if a.master:     # one pass, two files: the posting MP4 and a ProRes master
        fc.append(f"[{vout}]split[vpost][vmaster]"); maps[1] = "[vpost]"
        outs = ["-map", "[vmaster]"] + (["-map", maps[maps.index("-map", 2) + 1]] if maps.count("-map") > 1 else []) + \
               ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le",
                "-frames:v", str(man["frames"]), "-r", str(FPS), a.master]
    cmd += ["-filter_complex", ";".join(fc)] + maps + ["-frames:v", str(man["frames"]), "-r", str(FPS)] + Q["final"] + \
           ["-movflags", "+faststart", tmp_out] + outs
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
