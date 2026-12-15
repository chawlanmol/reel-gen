#!/usr/bin/env python3
"""Draft plan.json automatically from the reference reel, the song's beats and the footage scores.

Slots: one per reference shot (its length in beats; the preset's sequence decides what each shows,
or the reference's own shot content if the preset has no sequence), or, without a reference,
the preset's pacing over the profile's duration: longer shots when the music is quiet, shorter
when it's loud. Each slot gets the best unused footage window, preferring the slot's category
(or the preset's step order), sharp/steady/well-exposed footage and clips not used yet.
The hook (first shot) and the shot on a drop get the strongest footage; the drop gets the
profile's drop transition. Clips are fitted to their slot: slowed (down to 0.5x) if too short,
centred on their best part if too long. Good footage not used is added with keep=false so it
shows on the storyboard, ready to swap in.

usage: autoplan.py --work WORK [--profile brand-profile.json] [--preset coffee-asmr]
                   [--project NAME] [--line1 TEXT --line2 TEXT] [--duration 15] [--out plan.json]
reads WORK/segments.json (analyze.py) and WORK/reference.json (reference.py, optional)
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import load, save

SPEEDS = (0.5, 0.6, 0.75, 0.8, 1, 1.25, 1.5, 2)

def make_slots(ref, prof, pre, duration):
    """[(beats, category or None)] for the reel, plus the beat index each slot starts on."""
    shots = ref.get("shots") or []
    seq = pre.get("sequence") or []
    if len(shots) >= 3:
        # the reference sets the rhythm (cuts, holds); the preset sets the story order of your footage
        out = [dict(beats=s["beats"], category=s.get("category")) for s in shots]
        for i, s in enumerate(out):
            if seq: s["category"] = seq[min(len(seq) - 1, i * len(seq) // len(out))]
        if seq: out[-1]["category"] = seq[-1]
        return out
    beat = ref.get("beat") or 60 / 100
    energy = ref.get("energy") or []
    slow, fast = float(pre.get("beats", 2)), float(pre.get("beats_fast", 1))
    out, b = [], 0.0
    while b * beat < duration - 0.25:
        e = energy[int(b)] if int(b) < len(energy) else 0.5
        n = fast if e > 0.66 else slow
        out.append(dict(beats=n, category=None)); b += n
    for i, s in enumerate(out):                          # spread the preset's steps over the reel, in order
        if seq: s["category"] = seq[min(len(seq) - 1, i * len(seq) // len(out))]
    if seq and len(out) >= 2:
        out[-1]["category"] = seq[-1]; out[-1]["beats"] = max(out[-1]["beats"], slow)   # hold the payoff
    return out

def fit(seg, slot_sec, base_speed):
    """In-point and speed so the window fills the slot. Returns (in, speed) or None if it can't."""
    if seg["photo"]: return 0.0, 1
    avail = seg["scene_end"] - seg["start"]                 # can run on past the window, to the end of its shot
    for sp in sorted([s for s in SPEEDS if s <= base_speed], reverse=True):
        need = slot_sec * sp
        if need <= avail + 0.02:
            win = seg["end"] - seg["start"]
            start = seg["start"] + max(0.0, (win - need) / 2) if need < win else seg["start"]
            return round(start, 2), sp
    return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True); ap.add_argument("--profile"); ap.add_argument("--preset")
    ap.add_argument("--project", default="Reel"); ap.add_argument("--line1"); ap.add_argument("--line2")
    ap.add_argument("--duration", type=float); ap.add_argument("--out")
    a = ap.parse_args()
    prof = load(a.profile) if a.profile else {}
    pname = a.preset or prof.get("default_preset", "")
    pre = prof.get("presets", {}).get(pname, {})
    rp = os.path.join(a.work, "reference.json")
    ref = load(rp) if os.path.exists(rp) else {}
    segs = load(os.path.join(a.work, "segments.json"))
    duration = a.duration or prof.get("duration", 15)

    bt = ref.get("beat_times") or []
    b0 = bt[0] if bt else 0.0
    beat = ref.get("beat") or 0.6
    rel = [round(t - b0, 3) for t in bt]          # reel time 0 = the song's first beat (music starts at b0)
    slots = make_slots(ref, prof, pre, duration)
    # each drop goes to the shot playing when it hits (or one starting right on it): that shot gets the
    # strongest footage, and the cut into it the drop transition
    starts = [sum(x["beats"] for x in slots[:i]) for i in range(len(slots))]
    drop_slots = set()
    for d in ref.get("drops") or []:
        hit = [i for i in range(1, len(slots)) if starts[i] <= d + 0.5 and d - starts[i] < slots[i]["beats"]]
        if hit: drop_slots.add(hit[-1])

    pool = [s for s in segs if not s.get("reject") and not s.get("dup_of")]
    used_scene, used_clip, shots = set(), {}, []
    b = 0.0
    for i, sl in enumerate(slots):
        slot_sec = sl["beats"] * beat
        b += sl["beats"]
        on_drop = i in drop_slots
        best, best_v = None, -9
        for s in pool:
            if (s["clip"], s["scene"]) in used_scene: continue
            f = fit(s, slot_sec, float(pre.get("speed", 1)))
            if not f: continue
            v = 0.55 * s["score"]
            if sl["category"]: v += 0.45 * (s.get("probs") or {}).get(sl["category"], 0)
            if i == 0 or on_drop: v += 0.25 * s["score"]                 # strongest image for hook and drop
            v -= 0.3 * used_clip.get(s["clip"], 0)                       # spread over different clips
            if f[1] < 1: v -= 0.05                                       # small cost for slowing
            if v > best_v: best, best_v, best_fit = s, v, f
        if not best: break
        used_scene.add((best["clip"], best["scene"])); used_clip[best["clip"]] = used_clip.get(best["clip"], 0) + 1
        cat = best.get("category", "")
        audio = "original" if pre.get("audio") == "original" and cat in (pre.get("asmr") or []) else "mute"
        shots.append(dict(id=f"s{i + 1}", label=f"{cat.capitalize() or 'Shot'} ({best['clip']})", file=best["file"],
                          **{"in": best_fit[0]}, beats=sl["beats"], speed=best_fit[1],
                          motion=pre.get("motion", prof.get("motion", "push-in")), look=prof.get("look", "calm"),
                          transition=pre.get("transition", prof.get("transition", "cut")), audio=audio, keep=True,
                          info=f"{cat} · quality {best['score']:.2f}" + (" · on the drop" if on_drop else ""),
                          _drop=on_drop))
    for i, s in enumerate(shots):              # the cut INTO a drop gets the drop transition
        if s.pop("_drop") and i > 0: shots[i - 1]["transition"] = prof.get("drop_transition", "flash")
    if shots: shots[-1]["transition"] = "cut"
    # spares: the best unused shot of each scene, so the storyboard can swap them in
    spare, seen = [], set()
    for s in sorted(pool, key=lambda s: -s["score"]):
        k = (s["clip"], s["scene"])
        if k in used_scene or k in seen: continue
        seen.add(k); spare.append(s)
    for j, s in enumerate(spare[:12]):
        cat = s.get("category", "")
        shots.append(dict(id=f"x{j + 1}", label=f"{cat.capitalize() or 'Spare'} ({s['clip']})", file=s["file"],
                          **{"in": s["start"]}, beats=2, speed=1, motion=pre.get("motion", "push-in"),
                          look=prof.get("look", "calm"), transition="cut",
                          audio="original" if cat in (pre.get("asmr") or []) and pre.get("audio") == "original" else "mute",
                          keep=False, info=f"spare · {cat} · quality {s['score']:.2f}"))
    t = prof.get("title", {})
    plan = dict(project=a.project, profile=os.path.abspath(a.profile) if a.profile else "", preset=pname,
                beat=round(beat, 4), fps=30,
                title=dict(line1=a.line1 if a.line1 is not None else t.get("line1", ""),
                           line2=a.line2 if a.line2 is not None else t.get("line2", ""), pos=t.get("pos", "top")),
                shots=shots)
    if rel: plan["beat_times"] = rel
    if ref.get("audio"): plan["music"] = dict(file=ref["audio"], start=round(b0, 3))
    out = a.out or os.path.join(a.work, "plan.json")
    save(plan, out)
    kept = [s for s in shots if s["keep"]]
    total = sum(s["beats"] for s in kept)
    print(f"plan: {len(kept)} shots ({pname or 'no preset'}), {total:g} beats ≈ {total * beat:.1f}s, "
          f"{len(shots) - len(kept)} spares")
    for n, s in enumerate(kept, 1):
        print(f"  {n:>2}. {s['label']:<24} {s['beats']:g} beats  {s['speed']:g}x  {s['transition']:<8} {s['info']}")
    print("wrote", out)

if __name__ == "__main__":
    main()
