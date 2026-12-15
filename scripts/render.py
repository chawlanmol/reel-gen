#!/usr/bin/env python3
"""Render every kept shot of plan.json to its own clip, frame-exact on the beat grid.

Each shot is rendered straight from the original file (HDR tone-mapped, graded, sped up or slowed,
with a slow move) and cached by its settings, so a change re-renders only the shots it touches.
Slow motion on footage below ~30 fps after slowing gets motion-interpolated frames.

usage: render.py plan.json --work WORK [--jobs 2]
writes WORK/cache/<key>.mp4 and WORK/manifest.json (read by assemble.py)
"""
import argparse, os, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from common import (FPS, probe, canvas_filter, motion_filter, look_filter, dims,
                    grid, cache_key, load, save, run)

ENC = ["-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p", "-an"]

def frames_in(path):
    r = run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
             "stream=nb_read_frames", "-of", "csv=p=0", path])
    try: return int(r.stdout.strip().split(",")[0])
    except ValueError: return -1

def render_one(item, work, infos, plan):
    s, n, tail = item["shot"], item["n"], item["tail"]
    total = n + tail
    W, H, CANVAS, CANVAS_INTERP = dims(plan)
    look = look_filter(s.get("look", "calm"), plan)
    out = os.path.join(work, "cache", cache_key(s, n, tail, f"{W}x{H}|{look}") + ".mp4")
    item["path"] = out
    if os.path.exists(out): return s.get("label", s["id"]), "cached"
    info = infos[s["file"]]
    D = total / FPS
    motion = motion_filter(s.get("motion", "push-in"), D, OUT_W=W, OUT_H=H)
    fx, fy = float(s.get("fx", 0.5)), float(s.get("fy", 0.5))
    tmp = out[:-4] + "_tmp.mp4"
    if info["photo"]:
        vf = f"{canvas_filter(info, *CANVAS, fx, fy)},loop=-1:1,setpts=N/({FPS}*TB),{look},{motion}"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", s["file"], "-vf", vf, "-frames:v", str(total)] + ENC + [tmp]
    else:
        sp = float(s.get("speed", 1.0))
        interp = sp < 1 and info["fps"] * sp < 29.5
        cw, ch = CANVAS_INTERP if interp else CANVAS
        core = canvas_filter(info, cw, ch, fx, fy) + f",setpts=(PTS-STARTPTS)/{sp}"
        core += (f",minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" if interp else f",fps={FPS}")
        srclen = D * sp + 0.3
        start = float(s.get("in", 0))
        if start + D * sp > info["duration"] + 0.02:
            start = max(0.0, info["duration"] - D * sp - 0.02)   # keep the shot inside the clip
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{srclen:.3f}", "-i", s["file"],
               "-vf", f"{core},{look},{motion}", "-frames:v", str(total)] + ENC + [tmp]
    t0 = time.time(); r = run(cmd)
    if r.returncode != 0: return s.get("label", s["id"]), "FAILED: " + r.stderr[-400:]
    got = frames_in(tmp)
    if got != total: return s.get("label", s["id"]), f"FAILED: {got} of {total} frames (clip too short for this in-point and speed?)"
    os.rename(tmp, out)
    return s.get("label", s["id"]), f"{time.time() - t0:.0f}s"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan"); ap.add_argument("--work", required=True); ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    plan = load(a.plan)
    os.makedirs(os.path.join(a.work, "cache"), exist_ok=True)
    items = grid(plan)
    infos = {}
    for it in items:
        f = it["shot"]["file"]
        if f not in infos: infos[f] = probe(f)
    # slow, interpolated shots take longest: start them first
    order = sorted(items, key=lambda it: not (float(it["shot"].get("speed", 1)) < 1))
    failed = False
    with ThreadPoolExecutor(a.jobs) as ex:
        for label, msg in ex.map(lambda it: render_one(it, a.work, infos, plan), order):
            print(f"shot {label}: {msg}", flush=True); failed |= msg.startswith("FAILED")
    manifest = [{"id": it["shot"]["id"], "label": it["shot"].get("label", ""), "path": it["path"], "start": it["start"],
                 "n": it["n"], "tail": it["tail"], "xfade": it["xfade"]} for it in items]
    save({"fps": FPS, "frames": sum(it["n"] for it in items), "shots": manifest}, os.path.join(a.work, "manifest.json"))
    print(("SOME SHOTS FAILED" if failed else "DONE"), f"{len(items)} shots, {sum(it['n'] for it in items) / FPS:.2f}s")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
