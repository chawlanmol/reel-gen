"""The ASMR layer: clean coffee sounds from the skill's own library (sounds/), laid on the actions in the picture.

A phone's mic hears the room (wind, traffic, voices) as loudly as the coffee, so a reel whose story names its
sounds mutes every clip and plays recorded ones instead. Each story step that makes a sound says which one
("sound": "pour" in story.json; autoplan puts it on the step's shots as "sfx"), and it plays where that action
is on screen, by the kind's mode in sounds/library.json:
  continuous (pour, drip, beans, grounds, mugpour): from where the action starts to where it ends, straight across
             cuts where it continues, at natural speed (the picture may be sped up, the sound never is);
  motion     (bag, swirl): its loudness follows how much the picture moves, so the crinkle comes with the hand;
  once       (sip, clink): one hit at the step's "sound_at" second in its clip.
A step's "sound_span": [from, to] (seconds in its clip) narrows the sound to that part of the action (only while
the kettle pours); without it the sound covers the step's shots.

build(plan, manifest_shots, work) -> WORK/asmr.wav (48 kHz stereo, the reel's length) or None; it also writes
WORK/asmr.json, where each sound sits on the reel (to check against the picture).
  $PY scripts/sfx.py WORK/plan.json --work WORK      # build it alone and print the list
"""
import argparse, json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load, save, probe, FPS

SR = 48000
LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sounds")

def _decode(path, ss=None, t=None, vf=None, gray=None):
    cmd = ["ffmpeg", "-nostdin", "-v", "error"] + (["-ss", f"{ss:.3f}"] if ss is not None else []) + ["-i", path] + \
          (["-t", f"{t:.3f}"] if t is not None else [])
    if gray:
        w, h = gray
        cmd += ["-vf", f"fps={FPS},scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
        raw = subprocess.run(cmd, capture_output=True).stdout
        return np.frombuffer(raw, np.uint8)[: len(raw) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
    cmd += ["-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    return np.frombuffer(raw, np.float32)[: len(raw) // 8 * 2].reshape(-1, 2).astype(np.float64)

def _fill(clip, n, offset):
    """n samples of clip from offset, looped with a 0.3 s crossfade when the action outlasts the recording."""
    out = np.zeros((n, 2))
    if not len(clip): return out
    xf, pos, k = int(0.3 * SR), 0, offset % len(clip)
    while pos < n:
        piece = clip[k:k + (n - pos)].copy()
        if pos > 0 and len(piece) > xf:                   # crossfade into the loop's next pass
            ramp = np.linspace(0, 1, xf)[:, None]
            pos -= xf
            out[pos:pos + xf] *= 1 - ramp
            piece[:xf] *= ramp
        out[pos:pos + len(piece)] += piece
        pos += len(piece); k = 0
    return out[:n]

def _env(n, fi, fo):
    e = np.ones(n); a, b = min(n, int(fi * SR)), min(n, int(fo * SR))
    if a: e[:a] = np.linspace(0, 1, a)
    if b: e[n - b:] = np.minimum(e[n - b:], np.linspace(1, 0, b))
    return e[:, None]

def _motion(shots_):
    """Per-frame picture movement over a run of rendered shots (the cut frames themselves don't count)."""
    vals = []
    for m in shots_:
        g = _decode(m["path"], t=m["n"] / FPS, gray=(54, 96))
        d = np.r_[0.0, np.abs(np.diff(g, axis=0)).mean((1, 2))] if len(g) else np.zeros(1)
        d = np.resize(d, m["n"]); d[0] = d[1] if len(d) > 1 else 0
        vals.append(d)
    v = np.concatenate(vals)
    v = np.convolve(v, np.ones(5) / 5, mode="same")
    lo, hi = np.percentile(v, 15), np.percentile(v, 95)
    return np.clip((v - lo) / max(1e-6, hi - lo), 0, 1) ** 0.7

def build(plan, man_shots, work, lib=None):
    lib = lib or load(os.path.join(LIB, "library.json"))
    by_id = {s["id"]: s for s in plan["shots"]}
    total = sum(m["n"] for m in man_shots) / FPS
    # 1. where each step's sound sits on the reel, shot by shot (the clip clock -> the reel clock, as render.py)
    segs = []
    for m in man_shots:
        s = by_id.get(m["id"], {})
        fx = s.get("sfx")
        if not fx or fx.get("kind") not in lib: continue
        info = probe(s["file"]); sp = float(s.get("speed", 1.0))
        D = (m["n"] + m["tail"]) / FPS; c0 = float(s.get("in", 0))
        if c0 + D * sp > info["duration"] + 0.02: c0 = max(0.0, info["duration"] - D * sp - 0.02)
        t0, t1 = m["start"] / FPS, (m["start"] + m["n"]) / FPS
        span = fx.get("span") or [-1e9, 1e9]
        a = max(t0, t0 + (float(span[0]) - c0) / sp); b = min(t1, t0 + (float(span[1]) - c0) / sp)
        at = None
        if fx.get("at") is not None:
            ta = t0 + (float(fx["at"]) - c0) / sp
            at = ta if t0 - 0.02 <= ta < t1 else None
        segs.append(dict(kind=fx["kind"], step=s.get("step") or s.get("label"), a=a, b=b, at=at, shots=[m]))
    # a continuing action is one sound: join its shots where one ends as the next begins
    runs = []
    for g in segs:
        r = runs[-1] if runs else None
        if r and r["kind"] == g["kind"] and r["step"] == g["step"] and g["a"] - r["b"] < 0.05 and r["shots"][-1]["start"] + r["shots"][-1]["n"] == g["shots"][0]["start"]:
            r["b"] = max(r["b"], g["b"]); r["shots"] += g["shots"]
            if r["at"] is None: r["at"] = g["at"]
        elif g["b"] > g["a"] or g["at"] is not None:
            runs.append(dict(g))
    # 2. lay each one down
    out = np.zeros((int(total * SR) + SR, 2)); used = {}; report = []
    cache = {}
    for r in runs:
        k = lib[r["kind"]]; mode = k.get("mode", "continuous")
        nth = used.get(r["kind"], 0); used[r["kind"]] = nth + 1
        f = k["files"][nth % len(k["files"])]
        if f not in cache: cache[f] = _decode(os.path.join(LIB, f))
        clip = cache[f] * 10 ** (float(k.get("gain_db", 0)) / 20)
        if mode == "once":
            if r["at"] is None: print(f"  {r['kind']}: sound_at isn't on screen in '{r['step']}', skipped"); continue
            i = int(max(0.0, r["at"] - 0.03) * SR); y = clip[: len(out) - i]
            out[i:i + len(y)] += y
            report.append(dict(kind=r["kind"], step=r["step"], at=round(r["at"], 3), file=f)); continue
        i, n = int(r["a"] * SR), int((r["b"] - r["a"]) * SR)
        if n <= 0: continue
        # the same recording used again starts further in, so two pours don't sound identical
        y = _fill(clip, n, int((nth // len(k["files"])) * 2.7 * SR))
        if mode == "motion":
            mv = _motion(r["shots"])
            # the run's frames -> the sound's samples (the run covers the shots; the sound covers a..b within them)
            t_frames = r["shots"][0]["start"] / FPS + np.arange(len(mv)) / FPS
            ts = r["a"] + np.arange(n) / SR
            y = y * (0.06 + 0.94 * np.interp(ts, t_frames, mv))[:, None]
        y = y * _env(n, float(k.get("fade_in", 0.1)), float(k.get("fade_out", 0.25)))
        out[i:i + n] += y
        report.append(dict(kind=r["kind"], step=r["step"], start=round(r["a"], 3), end=round(r["b"], 3), mode=mode, file=f))
    out = out[: int(total * SR)]
    if not report: return None
    pk = np.abs(out).max()
    if pk > 0.89: out *= 0.89 / pk                           # headroom: the loudest hit peaks at -1 dBFS
    path = os.path.join(work, "asmr.wav")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s16le", path], input=out.astype(np.float32).tobytes(), check=True)
    save(report, os.path.join(work, "asmr.json"))
    return path

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("--work", required=True)
    a = ap.parse_args()
    plan, man = load(a.plan), load(os.path.join(a.work, "manifest.json"))
    p = build(plan, man["shots"], a.work)
    if not p: print("no shot names a sound (story.json \"sound\")"); return
    for r in load(os.path.join(a.work, "asmr.json")):
        when = f"{r['at']:6.2f}s" if "at" in r else f"{r['start']:6.2f}-{r['end']:6.2f}s"
        print(f"  {when}  {r['kind']:8} {r.get('mode', 'once'):10} {r['step']}")
    print("wrote", p)

if __name__ == "__main__":
    main()
