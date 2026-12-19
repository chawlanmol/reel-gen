#!/usr/bin/env python3
"""Render every kept shot of plan.json to its own clip, frame-exact on the beat grid.

Each shot is rendered straight from the original file (HDR tone-mapped, graded, sped up or slowed,
with a slow move) and cached by its settings, so a change re-renders only the shots it touches.
Slow motion on footage below ~30 fps after slowing gets motion-interpolated frames.

usage: render.py plan.json --work WORK [--jobs 2]
writes WORK/cache/<key>.mp4 and WORK/manifest.json (read by assemble.py)
"""
import argparse, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from common import (FPS, probe, canvas_filter, motion_filter, look_filter, source_stats, dims,
                    grid, cache_key, load, save, run, sdr_proxy)

ENC = ["-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p", "-an"]

def frames_in(path):
    r = run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
             "stream=nb_read_frames", "-of", "csv=p=0", path])
    try: return int(r.stdout.strip().split(",")[0])
    except ValueError: return -1

def shot_effects(items, i):
    """The shot's own effects plus the halves of a zoom-blur transition on either side of it."""
    s = items[i]["shot"]
    eff = [dict(e) for e in s.get("effect") or []]
    if s.get("transition") == "zoom-blur" and i < len(items) - 1:
        eff.append({"type": "zoom-blur-out", "dur": float(s.get("tdur", 0.3))})
    if i and items[i - 1]["shot"].get("transition") == "zoom-blur":
        eff.append({"type": "zoom-blur-in", "dur": float(items[i - 1]["shot"].get("tdur", 0.3))})
    return eff

def render_one(item, work, infos, plan):
    import fx as FX
    s, n, tail = item["shot"], item["n"], item["tail"]
    total = n + tail
    W, H, CANVAS, CANVAS_INTERP = dims(plan)
    effects = item.get("effects") or []
    reveal = next((e for e in effects if e["type"] == "text-reveal"), None)
    sdr = item.get("sdr") or {}                 # HDR clips are read from their SDR proxy (common.sdr_proxy)
    src = sdr.get(s["file"], s["file"])
    if reveal and reveal["src"] in sdr: reveal = dict(reveal, src=sdr[reveal["src"]])
    fx, fy = float(s.get("fx", 0.5)), float(s.get("fy", 0.5))
    lk = s.get("look", "calm")
    # the reference look is fitted to one frame of the clip: the same frame for every shot of that clip (the
    # first one's in-point), or continuing cuts jump in colour where the footage doesn't
    t_look = float(item.get("look_t", s.get("in", 0)))
    stats = source_stats(reveal["src"] if reveal else src, float(reveal["time"]) if reveal else t_look,
                         infos[reveal["src"]] if reveal else infos[src], fx, fy) if lk == "reference" else None
    look = look_filter(lk, plan, stats)
    out = os.path.join(work, "cache", cache_key(s, n, tail, f"{W}x{H}|{look}|{json.dumps(effects, sort_keys=True)}"
                                                 f"|sdr={os.path.basename(src) if src != s['file'] else ''}|canvas2") + ".mp4")
    item["path"] = out
    if os.path.exists(out): return s.get("label", s["id"]), "cached"
    if reveal:
        # the lettering-lights-up source clip (canvas size, ungraded), then rendered like any clip from 0
        src = os.path.join(work, "cache", "reveal_" + cache_key(s, total, 0, json.dumps(reveal, sort_keys=True)) + ".mp4")
        if not os.path.exists(src): FX.reveal(reveal, CANVAS, FPS, total + 2, src)
        s = dict(s, file=src, **{"in": 0, "speed": 1, "fx": 0.5, "fy": 0.5})
        infos[src] = probe(src)
    else:
        s = dict(s, file=src)
    info = infos[s["file"]]
    D = total / FPS
    motion = motion_filter(s.get("motion", "push-in"), D, amount=float(s.get("motion_amount") or 0.04), OUT_W=W, OUT_H=H)
    fx, fy = float(s.get("fx", 0.5)), float(s.get("fy", 0.5))
    tmp = out[:-4] + "_tmp.mp4"
    if info["photo"]:
        vf = f"{canvas_filter(info, *CANVAS, fx, fy)},loop=-1:1,setpts=N/({FPS}*TB),{look},{motion}"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", s["file"], "-vf", vf, "-frames:v", str(total)] + ENC + [tmp]
    else:
        sp = float(s.get("speed", 1.0))
        interp = sp < 1 and info["fps"] * sp < 29.5
        cw, ch = CANVAS_INTERP if interp else CANVAS
        if s.get("motion", "push-in") == "static": cw, ch = W, H     # nothing moves: one scaling step, straight to size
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
    FX.post(tmp, effects, FPS)            # panels, punch-ins, tone jumps, zoom-blur ramps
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
    for i, it in enumerate(items):
        it["effects"] = shot_effects(items, i)
        for f in [it["shot"]["file"]] + [e["src"] for e in it["effects"] if e.get("src")]:
            if f not in infos: infos[f] = probe(f)
    # HDR clips: Apple's SDR conversion, made once per clip before rendering (two at a time)
    hdr = [f for f, i in infos.items() if i.get("hdr")]
    sdr = {}
    if hdr:
        with ThreadPoolExecutor(2) as ex:
            for f, px in zip(hdr, ex.map(lambda f: sdr_proxy(f, infos[f]), hdr)):
                if px: sdr[f] = px; infos[px] = probe(px)
        if sdr: print(f"{len(sdr)} HDR clips read through Apple's SDR conversion", flush=True)
    first_in = {}
    for it in items: first_in.setdefault((it["shot"]["file"], it["shot"].get("fx", 0.5), it["shot"].get("fy", 0.5)), it["shot"].get("in", 0))
    for it in items:
        it["sdr"] = sdr
        it["look_t"] = first_in[(it["shot"]["file"], it["shot"].get("fx", 0.5), it["shot"].get("fy", 0.5))]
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
