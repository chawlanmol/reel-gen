#!/usr/bin/env python3
"""Summarise analysed raw footage into footage.json: what a reference reel must fit.

Reads WORK/segments.json (analyze.py output) and writes WORK/footage.json:
usable seconds per category (quality-weighted), usable window/scene/clip counts,
total usable seconds, and a preset + hashtag-set guess from the category mix.
The scout (reel-scout/scripts/match.py) scores candidate references against this,
so auto mode picks a trending reel that fits the footage instead of only a popular one.

usage: footage_profile.py --work WORK
Pure function profile(segments) is unit-tested in tests/test_footage_profile.py.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))

PROCESS = {"beans", "packaging", "grinding", "tamping", "brewing", "pouring", "latte art"}
CAFE = {"cafe", "people", "food", "sipping", "final reveal"}

def profile(segments):
    """segments.json rows -> footage profile dict. Only usable windows count:
    not rejected, not a near-duplicate of a better window."""
    good = [s for s in segments if not s.get("reject") and not s.get("dup_of")]
    cats, scenes, clips = {}, set(), set()
    usable_seconds = 0.0
    for s in good:
        secs = max(0.0, float(s.get("end", 0)) - float(s.get("start", 0)))
        if s.get("photo"): secs = max(secs, 1.5)          # a photo can hold a shot
        weight = secs * float(s.get("score", 0.5))
        usable_seconds += secs
        clips.add(s.get("clip")); scenes.add((s.get("clip"), s.get("scene")))
        # prob-weighted: a window that is 60% pouring / 30% brewing counts for both
        probs = s.get("probs") or ({s["category"]: 1.0} if s.get("category") else {})
        for name, p in probs.items():
            cats[name] = cats.get(name, 0.0) + weight * float(p)
    cats = {k: round(v, 2) for k, v in sorted(cats.items(), key=lambda kv: -kv[1]) if v > 0.05}
    process = sum(v for k, v in cats.items() if k in PROCESS)
    cafe = sum(v for k, v in cats.items() if k in CAFE)
    kind = "cafe" if cafe > process * 1.2 else "process" if process >= cafe else "generic"
    return dict(
        categories=cats,                       # quality-weighted usable seconds per category
        usable_windows=len(good), usable_scenes=len(scenes), clips=len(clips),
        usable_seconds=round(usable_seconds, 1),
        avg_window=round(usable_seconds / len(good), 2) if good else 0,
        kind=kind,
        preset_guess="cafe-visit" if kind == "cafe" else "coffee-asmr",
        hashtag_set=kind,
    )

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--work", required=True)
    a = ap.parse_args()
    seg_p = os.path.join(a.work, "segments.json")
    if not os.path.exists(seg_p): sys.exit(f"no {seg_p}: run analyze.py first")
    out = profile(json.load(open(seg_p)))
    p = os.path.join(a.work, "footage.json")
    json.dump(out, open(p, "w"), indent=1)
    top = ", ".join(f"{k} {v:g}s" for k, v in list(out["categories"].items())[:6])
    print(f"footage: {out['usable_windows']} usable windows, {out['usable_seconds']}s, "
          f"{out['kind']} ({top}) -> {p}")

if __name__ == "__main__":
    main()
