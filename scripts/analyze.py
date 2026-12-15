#!/usr/bin/env python3
"""Look at every clip and find its best moments, automatically.

1. Probe, drop exact duplicate files, draw contact sheets (probe.py).
2. Split each clip into scenes (PySceneDetect) and windows of up to ~3 s.
3. Score every window on what the 9:16 crop will show (OpenCV): sharpness, exposure,
   stability (handheld shake) and composition (is the subject near the centre or a third).
4. Mark unusable windows (blurry, too dark/bright, shaky) and near-duplicates.
5. Say what each window shows with OpenCLIP, using the brand profile's categories.

usage: analyze.py --work WORK [--profile brand-profile.json] footage_file_or_folder ...
writes WORK/segments.json (read by autoplan.py), WORK/clips.json and WORK/sheets/
Results are cached per clip in WORK/analysis/, so re-runs with more footage are quick.
"""
import argparse, hashlib, json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from common import canvas_filter, load, save, HWDEC
from probe import run_probe

FW, FH, SFPS = 288, 512, 4            # analysis frames: 9:16 crop, 4 per second
WEIGHTS = {"sharp": 0.35, "exposure": 0.25, "stability": 0.25, "composition": 0.15}
LIMITS = {"sharp": 0.3, "exposure": 0.3, "stability": 0.2}   # below these a window is rejected
REASONS = {"sharp": "blurry", "exposure": "too dark or too bright", "stability": "shaky"}

def frames(info):
    """Small 9:16 frames, 4 per second (hardware decode; frames dropped before scaling, so it's quick)."""
    vf = ("" if info["photo"] else f"fps={SFPS},") + canvas_filter(info, FW, FH)
    hw = [] if info["photo"] else HWDEC
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error"] + hw + ["-i", info["path"], "-vf", vf, "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, FH, FW, 3)

def scenes(info, fr):
    """Scene list for a clip: PySceneDetect's content detector run on the frames already decoded."""
    if info["photo"] or len(fr) < 3 * SFPS: return [(0.0, info["duration"])]
    import cv2
    from scenedetect import ContentDetector, FrameTimecode
    det, cuts = ContentDetector(threshold=32, min_scene_len=SFPS), []
    for i, f in enumerate(fr):
        cuts += [c.seconds for c in det.process_frame(FrameTimecode(i, fps=float(SFPS)), cv2.cvtColor(f, cv2.COLOR_RGB2BGR))]
    edges = [0.0] + [c for c in cuts if 0.5 < c < info["duration"] - 0.5] + [info["duration"]]
    return list(zip(edges, edges[1:]))

def windows(s0, s1, size=3.0, step=1.5):
    if s1 - s0 <= size + 0.5: return [(s0, s1)]
    out, t = [], s0
    while t + size < s1: out.append((t, t + size)); t += step
    out.append((max(s0, s1 - size), s1))
    return out

def saliency_centre(gray):
    """Spectral-residual saliency: where the eye goes. Returns (x, y) in 0-1."""
    import cv2
    g = cv2.resize(gray, (64, 114)).astype(np.float32)
    F = np.fft.fft2(g)
    la, ph = np.log(np.abs(F) + 1e-6), np.angle(F)
    sal = np.abs(np.fft.ifft2(np.exp(la - cv2.blur(la, (3, 3)) + 1j * ph))) ** 2
    sal = cv2.GaussianBlur(sal.astype(np.float32), (9, 9), 2.5)
    m = sal >= np.percentile(sal, 90)
    ys, xs = np.nonzero(m)
    return xs.mean() / 64, ys.mean() / 114

def metrics(fr):
    """Quality of a run of frames, each 0-1 (1 = best)."""
    import cv2
    gray = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in fr]
    # fine detail vs. detail at half size: ~1.9 when in focus, falls fast with focus or motion blur,
    # and unlike raw Laplacian variance it doesn't mistake a smooth subject for a blurry one
    ratio = np.median([cv2.Laplacian(g, cv2.CV_64F).var() / max(1e-6, cv2.Laplacian(cv2.pyrDown(g), cv2.CV_64F).var())
                       for g in gray])
    sharp = float(np.clip((ratio - 0.25) / 0.9, 0, 1))
    y = np.stack(gray).astype(np.float32) / 255
    mean, lo, hi = y.mean(), (y < 0.03).mean(), (y > 0.97).mean()
    exposure = float(np.clip(1 - abs(mean - 0.45) / 0.35 - 2 * (lo + hi), 0, 1))
    if len(gray) > 2:
        sh = [cv2.phaseCorrelate(gray[i].astype(np.float32), gray[i + 1].astype(np.float32))[0] for i in range(len(gray) - 1)]
        sh = np.array(sh)
        jitter = np.abs(np.diff(sh, axis=0)).sum(axis=1).mean()      # shake = direction changes, not smooth pans
        drift = np.abs(sh).sum(axis=1).mean()
        stability = float(np.exp(-(jitter + 0.15 * drift) / 8))
    else:
        stability = 1.0
    cx, cy = saliency_centre(gray[len(gray) // 2])
    pts = [(0.5, 0.5), (1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3)]
    composition = float(np.clip(1 - min(np.hypot(cx - px, cy - py) for px, py in pts) / 0.3, 0, 1))
    return dict(sharp=round(sharp, 3), exposure=round(exposure, 3), stability=round(stability, 3),
                composition=round(composition, 3))

def analyse_clip(info, cache_dir):
    st = os.stat(info["path"])
    key = hashlib.md5(f"{info['path']}|{st.st_size}|{st.st_mtime}|v3".encode()).hexdigest()[:12]
    cp = os.path.join(cache_dir, key + ".json")
    if os.path.exists(cp): return load(cp)
    from PIL import Image
    import vision
    fr = frames(info)
    segs = []
    for si, (s0, s1) in enumerate(scenes(info, fr)):
        for w0, w1 in windows(s0, s1):
            idx = [i for i in range(len(fr)) if w0 <= i / SFPS < w1] or [min(len(fr) - 1, int(w0 * SFPS))]
            if not len(fr): continue
            seg = dict(clip=info["id"], file=info["path"], photo=info["photo"], scene=si, scene_end=round(s1, 3),
                       start=round(w0, 3), end=round(w1, 3))
            seg.update(metrics(fr[idx]))
            pick = [idx[0], idx[len(idx) // 2], idx[-1]]
            seg["_frames"] = pick
            segs.append(seg)
    if segs:   # CLIP: average of first, middle and last frame of each window
        ims = [Image.fromarray(fr[i]) for s in segs for i in s["_frames"]]
        v = vision.embed_images(ims).reshape(len(segs), 3, -1).mean(axis=1)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        for s, e in zip(segs, v):
            s["embedding"] = [round(float(x), 4) for x in e]
            del s["_frames"]
    save(segs, cp)
    return segs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True); ap.add_argument("--profile")
    ap.add_argument("inputs", nargs="+")
    a = ap.parse_args()
    prof = load(a.profile) if a.profile else {}
    weights = prof.get("quality_weights", WEIGHTS)
    clips = run_probe(a.work, a.inputs)
    cache = os.path.join(a.work, "analysis"); os.makedirs(cache, exist_ok=True)
    segs = []
    for c in clips:
        got = analyse_clip(c, cache)
        print(f"  {c['id']:>3} {c['name']:<28} {len(got)} window(s)", flush=True)
        segs += got
    # quality score and rejects
    for i, s in enumerate(segs):
        s["id"] = f"{s['clip']}{i}"
        s["score"] = round(sum(weights[k] * s[k] for k in weights) / sum(weights.values()), 3)
        bad = [REASONS[k] for k, lim in LIMITS.items() if s[k] < lim]
        s["reject"] = ", ".join(bad)
    # what it shows
    import vision
    E = np.array([s["embedding"] for s in segs]) if segs else np.zeros((0, 512))
    for s, p in zip(segs, vision.classify(E, prof.get("categories") or {})):
        if p:
            s["category"] = next(iter(p)); s["probs"] = dict(list(p.items())[:3])
    # near-duplicates across different shots (same moment filmed twice, re-exports, bursts)
    order = sorted(range(len(segs)), key=lambda i: -segs[i]["score"])
    sim = E @ E.T if len(E) else E
    for a_i, i in enumerate(order):
        for j in order[:a_i]:
            same_shot = segs[i]["clip"] == segs[j]["clip"] and segs[i]["scene"] == segs[j]["scene"]
            if not same_shot and sim[i, j] > 0.95 and not segs[j].get("dup_of"):
                segs[i]["dup_of"] = segs[j]["id"]; break
    out = [{k: v for k, v in s.items() if k != "embedding"} for s in segs]
    save(out, os.path.join(a.work, "segments.json"))
    good = [s for s in out if not s["reject"] and not s.get("dup_of")]
    print(f"{len(out)} windows from {len(clips)} clips: {len(good)} usable, "
          f"{sum(1 for s in out if s['reject'])} rejected, {sum(1 for s in out if s.get('dup_of'))} duplicates")
    cats = {}
    for s in good: cats[s.get("category", "?")] = cats.get(s.get("category", "?"), 0) + 1
    print("usable by category:", ", ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])))
    print("wrote", os.path.join(a.work, "segments.json"))

if __name__ == "__main__":
    main()
