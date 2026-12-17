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
                    grid, cache_key, load, save, run, quality)

def frames_in(path):
    r = run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
             "stream=nb_read_frames", "-of", "csv=p=0", path])
    try: return int(r.stdout.strip().split(",")[0])
    except ValueError: return -1

def shot_effects(items, i):
    """The shot's own effects plus the halves of a zoom-blur transition on either side of it."""
    import cine
    s = items[i]["shot"]
    eff = [dict(e) for e in s.get("effect") or []]
    eff += cine.shot_extras(s, items[i]["n"] / FPS)          # storyboard fields: subject, overlay
    tr, prev = s.get("transition"), (items[i - 1]["shot"].get("transition") if i else None)
    if tr in ("zoom-blur",) + WHIPS and i < len(items) - 1:
        eff.append({"type": tr + "-out", "dur": float(s.get("tdur", 0.3 if tr == "zoom-blur" else 0.25))})
    if prev in ("zoom-blur",) + WHIPS:
        eff.append({"type": prev + "-in", "dur": float(items[i - 1]["shot"].get("tdur", 0.3 if prev == "zoom-blur" else 0.25))})
    return eff

WHIPS = ("whip-left", "whip-right", "whip-up", "whip-down")

def render_one(item, work, infos, plan):
    import fx as FX
    s, n, tail = item["shot"], item["n"], item["tail"]
    total = n + tail
    W, H, CANVAS, CANVAS_INTERP = dims(plan)
    Q = quality(plan)
    ENC = ["-r", str(FPS)] + Q["enc"] + ["-an"]
    effects = item.get("effects") or []
    reveal = next((e for e in effects if e["type"] == "text-reveal"), None)
    src = s["file"]
    fx, fy = float(s.get("fx", 0.5)), float(s.get("fy", 0.5))
    lk = s.get("look", "calm")
    stats = source_stats(reveal["src"] if reveal else src, float(reveal["time"]) if reveal else float(s.get("in", 0)),
                         infos[reveal["src"]] if reveal else infos[src], fx, fy) if lk == "reference" else None
    look = look_filter(lk, plan, stats, quality(plan)["pix"])
    out = os.path.join(work, "cache", cache_key(s, n, tail, f"{W}x{H}|{Q['pix']}|{look}|{json.dumps(effects, sort_keys=True)}") + Q["ext"])
    item["path"] = out
    if os.path.exists(out): return s.get("label", s["id"]), "cached"
    if reveal:
        # the lettering-lights-up source clip (canvas size, ungraded), then rendered like any clip from 0
        src = os.path.join(work, "cache", "reveal_" + cache_key(s, total, 0, json.dumps(reveal, sort_keys=True)) + ".mp4")
        if not os.path.exists(src): FX.reveal(reveal, CANVAS, FPS, total + 2, src)
        s = dict(s, file=src, **{"in": 0, "speed": 1, "fx": 0.5, "fy": 0.5})
        infos[src] = probe(src)
    info = infos[s["file"]]
    D = total / FPS
    motion = motion_filter(s.get("motion", "push-in"), D, amount=float(s.get("motion_amount") or 0.04), OUT_W=W, OUT_H=H)
    fx, fy = float(s.get("fx", 0.5)), float(s.get("fy", 0.5))
    tmp = out[:-4] + "_tmp" + Q["ext"]
    pix = Q["pix"]
    if info["photo"]:
        vf = f"{canvas_filter(info, *CANVAS, fx, fy, pix)},loop=-1:1,setpts=N/({FPS}*TB),{look},{motion}"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", s["file"], "-vf", vf, "-frames:v", str(total)] + ENC + [tmp]
    else:
        import cine
        sp = float(s.get("speed", 1.0))
        keys = cine.ramp_keys(s.get("ramp"))
        if keys:
            # speed ramp: source time -> output time along an eased speed curve. iPhone 60 fps footage gives
            # real frames down to 0.5x; slower than that is motion-interpolated.
            sp = 1.0
            setpts, used = cine.ramp_setpts(keys, D)
            slowest = min(k[1] for k in keys)
        else:
            setpts, used, slowest = f"setpts=(PTS-STARTPTS)/{sp}", D * sp, sp
        interp = slowest < 1 and info["fps"] * slowest < 29.5
        cw, ch = CANVAS_INTERP if interp else CANVAS
        core = canvas_filter(info, cw, ch, fx, fy, pix) + ("," + (f"setpts=PTS-STARTPTS,{setpts}" if keys else setpts))
        core += (f",minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" if interp else f",fps={FPS}")
        srclen = used + 0.3
        start = float(s.get("in", 0))
        if start + used > info["duration"] + 0.02:
            start = max(0.0, info["duration"] - used - 0.02)   # keep the shot inside the clip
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
