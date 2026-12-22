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

def start_time(plan, shots, k):
    from common import beat_time
    return beat_time(plan, sum(float(x["beats"]) for x in shots[:k] if x.get("keep", True)))

def best_lettering(pool, work):
    """The footage window with the biggest readable lettering (a sign, a menu board): for a text reveal.
    -> (segment, {"time", "lines"}) or None. OCR results are cached in WORK/analysis/text_*.json."""
    import hashlib, subprocess, ocr
    from common import probe, canvas_filter
    if not ocr.AVAILABLE: return None
    import numpy as np
    best, infos = None, {}
    for s in pool:
        if s.get("photo"): continue
        t = round((s["start"] + s["end"]) / 2, 2)
        key = hashlib.md5(f"{s['file']}|{t}".encode()).hexdigest()[:12]
        cp = os.path.join(work, "analysis", f"text_{key}.json")
        if os.path.exists(cp): found = load(cp)
        else:
            info = infos.setdefault(s["file"], probe(s["file"]))
            w, h = 720, 1280
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.3f}", "-i", s["file"], "-frames:v", "1",
                                "-vf", canvas_filter(info, w, h), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
            found = ocr.ocr(np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3), min_h=0.02) if len(r.stdout) == w * h * 3 else []
            save(found, cp)
        found = [o for o in found if len(ocr.letters(o["text"])) >= 3 and o["conf"] >= 0.5]
        if not found: continue
        main = max(found, key=lambda o: o["box"][2] * o["box"][3])
        lines = [main] + [o for o in found if o is not main and main["box"][1] + main["box"][3] - 0.01 <= o["box"][1]
                          <= main["box"][1] + main["box"][3] + 2.5 * main["box"][3]][:1]
        score = main["box"][2] * main["box"][3] * (0.5 + 0.5 * s["score"])
        if not best or score > best[0]:
            best = (score, s, dict(time=t, lines=[dict(text=o["text"], box=o["box"]) for o in lines]))
    return (best[1], best[2]) if best else None

def copy_style(shot, rshots, i, sign, seg, slot_sec, beat):
    """Copy reference shot i's style onto plan shot: camera move, look, the transition into the next shot,
    and every effect with its timing relative to the shot's start (the clocks are the same)."""
    rs = rshots[i]
    shot["look"] = "reference"
    mv = rs.get("motion", "static")
    steady = seg.get("photo") or seg.get("stability", 1) >= 0.7      # footage that moves already keeps its own move
    shot["motion"] = mv if (steady or mv == "static") else "static"
    if shot["motion"] != "static": shot["motion_amount"] = rs.get("motion_amount") or 0.04
    nxt = rshots[i + 1] if i + 1 < len(rshots) else None
    shot["transition"] = (nxt or {}).get("transition_in", "cut")
    if nxt and nxt.get("tdur_in"): shot["tdur"] = nxt["tdur_in"]
    eff, t0 = [], rs["start"]
    for e in rs.get("effects") or []:
        if e["type"] == "text-reveal":
            ev = dict(type="text-reveal", ticks=[round(t - t0, 3) for t in e["ticks"]],
                      dark_from=round(e["dark_from"] - t0, 3) if e.get("dark_from") is not None else 0.0, box=e["box"])
            if sign:
                ev.update(src=shot["file"], time=sign[1]["time"], lines=sign[1]["lines"])
                shot["label"] = f"Sign lights up: {sign[1]['lines'][0]['text']}"
            eff.append(ev)
        elif e["type"] == "panels":
            eff.append(dict(type="panels", orientation=e["orientation"], boxes=e["boxes"],
                            ticks=[round(t - t0, 3) for t in e["ticks"]], black_from=round(e["black_from"] - t0, 3),
                            fill=round(e["fill"] - t0, 3)))
        elif e["type"] in ("punch-in", "punch-out", "tone"):
            eff.append({k: v for k, v in dict(e, t=round(e["t"] - t0, 3)).items()})
    if rs.get("match_cut") and (rs["match_cut"].get("tone") or abs(rs["match_cut"]["zoom"] - 1) > 0.04):
        eff.append(dict(type="match-tone", tone=rs["match_cut"].get("tone"), zoom=rs["match_cut"]["zoom"]))
    if eff:
        shot["effect"] = eff
        shot["info"] = (shot.get("info", "") + " · copies: " + ", ".join(sorted({e["type"] for e in eff}))).strip(" ·")

def story_plan(steps, slot_secs, segs, beat):
    """Story order wins: fill the slots in order with the steps of WORK/story.json. Each step gets one or more
    consecutive slots (a long action continues over several; the split is chosen so long actions get long
    shots), so that its whole action, from its start to the moment it's complete, plays: slowed (pours look
    good slow) or sped up to 1.5x at most; when even that's too long the start is cut and the END is kept.
    -> [(step, slot index, file, in, speed, part)] or exits with the reason."""
    steps = [dict(s) for s in steps]
    n, M = len(steps), len(slot_secs)
    while n > M:                                    # more steps than shots: drop optional steps, latest first
        opt = [i for i, s in enumerate(steps) if s.get("optional")]
        if not opt: sys.exit(f"story has {n} required steps but the reference only {M} shots: mark some optional")
        steps.pop(opt[-1]); n -= 1
    span = [0.0 if s["_photo"] else float(s["out"]) - float(s["in"]) for s in steps]
    import math
    def cost(j, T):          # how badly step j's action fits T seconds of shots
        if steps[j]["_photo"]: return 0.3 * max(0.0, T - 2.5)
        r = span[j] / max(0.05, T)
        if r > 1.5: return 1.0 + 3 * math.log(r / 1.5)            # even at 1.5x the start must be cut
        if r > 1.0: return 0.6 * math.log(r)                       # sped up a little
        if r >= 0.6: return 0.4 * math.log(1 / r)                  # slowed a little (lovely on a pour)
        return 0.5 + 2 * math.log(0.6 / r)                         # would have to hold or repeat
    # split the shots into consecutive groups, one per step, at the lowest total cost (steps keep their order)
    pre_ = [0.0]
    for x in slot_secs: pre_.append(pre_[-1] + x)
    INF = float("inf")
    best = [[INF] * (M + 1) for _ in range(n + 1)]; cut = [[0] * (M + 1) for _ in range(n + 1)]
    best[0][0] = 0.0
    for j in range(1, n + 1):
        for e in range(j, M - (n - j) + 1):
            for b_ in range(j - 1, e):
                if best[j - 1][b_] == INF: continue
                v = best[j - 1][b_] + cost(j - 1, pre_[e] - pre_[b_])
                if v < best[j][e]: best[j][e], cut[j][e] = v, b_
    groups, e = [], M
    for j in range(n, 0, -1):
        b_ = cut[j][e]; groups.append(list(range(b_, e))); e = b_
    groups.reverse()
    # a story can say how many of the reference's shots each step takes ("shots": 3), to put each action on the
    # reference shots that show the same kind of moment (its montage of quick cuts, its long brew hold)
    if all(s.get("shots") for s in steps):
        if sum(int(s["shots"]) for s in steps) != M:
            sys.exit(f"story steps take {sum(int(s['shots']) for s in steps)} shots but the reference has {M}")
        groups, k = [], 0
        for s in steps: groups.append(list(range(k, k + int(s["shots"])))); k += int(s["shots"])
    def alloc(): return groups
    out = []
    for j, idx in enumerate(alloc()):
        s, T = steps[j], sum(slot_secs[i] for i in idx)
        if s["_photo"]:
            for part, i in enumerate(idx): out.append((s, i, s["_file"], 0.0, 1, part))
            continue
        # iPhone clips' video often ends a few frames before the file does: keep clear of the end, or render.py
        # pulls the shot earlier and a continuing shot repeats the end of the one before
        dur, a0, a1 = s["_duration"] - 0.15, float(s["in"]), float(s["out"])
        r = (a1 - a0) / T
        sp = next((x for x in SPEEDS if x >= r - 1e-6 and x <= 1.5), 1.5)
        while T * sp > dur and any(x < sp for x in SPEEDS):   # the clip must cover its shots at this speed
            sp = max(x for x in SPEEDS if x < sp)
        need = T * sp
        if need >= a1 - a0: start = a0 - (need - (a1 - a0)) / 2       # room to spare: a little lead-in and hold
        else: start = a1 - need                                         # too long even at 2x: keep the completion
        start = max(0.0, min(start, dur - need))
        t = start
        for part, i in enumerate(idx):
            out.append((s, i, s["_file"], round(t, 2), sp, part)); t += slot_secs[i] * sp
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True); ap.add_argument("--profile"); ap.add_argument("--preset")
    ap.add_argument("--project", default="Reel"); ap.add_argument("--line1"); ap.add_argument("--line2")
    ap.add_argument("--duration", type=float); ap.add_argument("--out")
    ap.add_argument("--story", help="WORK/story.json (story.py): the steps in a logical order; shots follow it")
    ap.add_argument("--style", choices=["reference", "brand"],
                    help="reference (default with a reference reel): copy its timing, transitions, moves, look, effects "
                         "and text exactly; brand: the profile's look, motion, transitions and title")
    a = ap.parse_args()
    prof = load(a.profile) if a.profile else {}
    pname = a.preset or prof.get("default_preset", "")
    pre = prof.get("presets", {}).get(pname, {})
    rp = os.path.join(a.work, "reference.json")
    ref = load(rp) if os.path.exists(rp) else {}
    segs = load(os.path.join(a.work, "segments.json"))
    duration = a.duration or prof.get("duration", 15)

    bt = ref.get("beat_times") or []
    beat = ref.get("beat") or 0.6
    rshots = ref.get("shots") or []
    style = a.style or ("reference" if len(rshots) >= 2 else "brand")
    if style == "reference" and rshots:
        # the reel's clock IS the reference's clock: the song plays from 0 as it does there, and every cut,
        # effect and text lands on the very same frame (so on the same beat, half beat or tick)
        b0 = 0.0
        rel = ([0.0] if bt and bt[0] > 0.02 else []) + [round(t, 3) for t in bt]
    else:
        b0 = bt[0] if bt else 0.0
        rel = [round(t - b0, 3) for t in bt]      # reel time 0 = the song's first beat (music starts at b0)
    slots = make_slots(ref, prof, pre, duration)
    if style == "reference" and rshots:
        import numpy as np
        gx = np.arange(len(rel))
        def gpos(t): return float(np.interp(t, rel, gx)) if t <= rel[-1] else len(rel) - 1 + (t - rel[-1]) / beat
        ends = [s["start"] for s in rshots[1:]] + [ref.get("duration") or rshots[-1]["end"]]
        for sl, rs, e in zip(slots, rshots, ends): sl["beats"] = round(gpos(e) - gpos(rs["start"]), 4)
    # each drop goes to the shot playing when it hits (or one starting right on it): that shot gets the
    # strongest footage, and the cut into it the drop transition
    starts = [sum(x["beats"] for x in slots[:i]) for i in range(len(slots))]
    drop_slots = set()
    for d in ref.get("drops") or []:
        hit = [i for i in range(1, len(slots)) if starts[i] <= d + 0.5 and d - starts[i] < slots[i]["beats"]]
        if hit: drop_slots.add(hit[-1])

    pool = [s for s in segs if not s.get("reject") and not s.get("dup_of")]
    forced = {}
    if style == "reference":
        for k, rs in enumerate(rshots[:len(slots)]):
            if any(e["type"] == "text-reveal" for e in rs.get("effects") or []):
                sign = best_lettering(pool, a.work)
                if sign: forced[k] = sign
    used_scene, used_clip, shots = set(), {}, []
    story = None
    sp_ = a.story or os.path.join(a.work, "story.json")
    if a.story or (os.path.exists(sp_) and style == "reference"):
        import story as ST
        st = load(sp_)
        for x in st["steps"]:
            c = ST.resolve(a.work, x["file"])
            if not c: sys.exit(f"story.json: no clip {x['file']!r} (run story.py sheet first)")
            x["_file"], x["_photo"], x["_duration"] = c["path"], c["photo"], c["duration"]
            if c["photo"]:          # photos are planned by their JPG (the canvas filter can't read HEIC)
                x["_file"] = next((g["file"] for g in segs if os.path.splitext(os.path.basename(g["file"]))[0]
                                   == os.path.splitext(c["name"])[0]), c["path"])
        # each slot's real length on screen: the reel is cut on the song's real beat times (common.grid), which
        # drift from a steady grid and stretch before the first beat, so beats * beat would misplace the in-point
        # of every shot that continues an action (the picture jumped back and the sound no longer matched it)
        from common import beat_time
        clock = {"beat": beat, "beat_times": rel if style == "reference" and rshots else []}
        edges = [0.0]
        for sl in slots: edges.append(edges[-1] + sl["beats"])
        secs = [round(beat_time(clock, edges[k + 1]) * 30) / 30 - round(beat_time(clock, edges[k]) * 30) / 30
                for k in range(len(slots))]
        story = story_plan(st["steps"], secs, segs, beat)
        forced = {}
    b = 0.0
    for i, sl in enumerate(slots if story is None else []):
        slot_sec = sl["beats"] * beat
        b += sl["beats"]
        on_drop = i in drop_slots
        best, best_v = None, -9
        cands = [forced[i][0]] if i in forced else pool
        # copying a reference with more shots than the footage has scenes: reuse scenes (other windows first)
        reuse = style == "reference" and all((s["clip"], s["scene"]) in used_scene for s in pool)
        for s in cands:
            if (s["clip"], s["scene"]) in used_scene and i not in forced and not reuse: continue
            if reuse and any(x["file"] == s["file"] and abs(float(x["in"]) - s["start"]) < 0.5 for x in shots): continue
            f = fit(s, slot_sec, float(pre.get("speed", 1))) if i not in forced else (forced[i][1]["time"], 1)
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
        if style == "reference" and i < len(rshots):
            copy_style(shots[-1], rshots, i, forced.get(i), best, slot_sec, beat)
    if story is not None:
        for stp, i, f, t_in, sp, part in story:
            seg = min((g for g in segs if g["file"] == f), key=lambda g: abs(g["start"] - t_in), default={})
            cat = seg.get("category", "")
            used_scene.update((g["clip"], g["scene"]) for g in segs if g["file"] == f)
            audio = "original" if pre.get("audio") == "original" and cat in (pre.get("asmr") or []) else "mute"
            sfx = None
            if any(x.get("sound") for x in st["steps"]):
                # the story names the ASMR: clean recorded sounds (sfx.py) laid on the actions, and every clip's own
                # sound muted (a phone mic hears the room: wind, voices, traffic, not the pour)
                audio = "mute"
                if stp.get("sound"):
                    sfx = {k: v for k, v in dict(kind=stp["sound"], span=stp.get("sound_span"), at=stp.get("sound_at")).items()
                           if v is not None}
            shots.append(dict(id=f"s{i + 1}", label=stp["what"] + (" (continues)" if part else ""), step=stp["what"], file=f,
                              **{"in": t_in}, beats=slots[i]["beats"], speed=sp, motion="static", look=prof.get("look", "calm"),
                              transition="cut", audio=audio, keep=True, info=f"story step · {sp:g}x", _drop=i in drop_slots,
                              **({"sfx": sfx} if sfx else {})))
            if style == "reference" and i < len(rshots):
                sign = None
                if any(e["type"] == "text-reveal" for e in rshots[i].get("effects") or []):
                    win = [g for g in pool if g["file"] == f and g["start"] < t_in + slots[i]["beats"] * beat * sp and g["end"] > t_in]
                    sign = best_lettering(win, a.work) if win else None
                    if sign: shots[-1]["in"] = sign[1]["time"]
                copy_style(shots[-1], rshots, i, sign, seg or {"stability": 1}, slots[i]["beats"] * beat, beat)
                if not sign: shots[-1]["label"] = stp["what"] + (" (continues)" if part else "")
    if story is not None:
        # a match cut's look jump (lights on, a zoom) belongs to one continuing picture; between two different clips
        # it is only a flicker (a same-backdrop montage reads as "same place" in the reference)
        for i, s in enumerate(shots):
            eff = s.get("effect") or []
            if any(e["type"] == "match-tone" for e in eff) and (i == 0 or shots[i - 1]["file"] != s["file"]):
                s["effect"] = [e for e in eff if e["type"] != "match-tone"]
                if not s["effect"]: s.pop("effect")
    for i, s in enumerate(shots):              # the cut INTO a drop gets the drop transition (brand style only)
        if s.pop("_drop") and i > 0 and style == "brand": shots[i - 1]["transition"] = prof.get("drop_transition", "flash")
    if style == "reference":
        # a match cut (same place, new look or zoom) continues the previous shot's footage
        for i, rs in enumerate(rshots[1:len(shots)], 1):
            if rs.get("match_cut") and i not in forced and story is None:
                p = shots[i - 1]
                shots[i]["file"] = p["file"]
                shots[i]["in"] = round(float(p["in"]) + p["beats"] * beat * float(p.get("speed", 1)), 2)
                shots[i]["label"] = p["label"] + " (continues)"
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
    plan["style"] = style
    if style == "reference":
        plan["reference_look"] = ref.get("grade") or {}
        plan["look_strength"] = 0.85   # grade v2: 0.7 washed out
        # on-screen text exactly as the reference has it (place, size, colour, timing, animation); the words
        # are the reference's until replaced with the user's own (Claude does that in the brief, step 3)
        line = [x for x in (a.line1, a.line2) if x]
        plan["texts"] = []
        for k, t in enumerate(ref.get("texts") or []):
            plan["texts"].append(dict(t, text=line[k] if k < len(line) else t["text"], replace=k >= len(line)))
        for k, sh in enumerate(shots):
            for e in sh.get("effect") or []:
                if e["type"] == "text-reveal" and not e.get("src"):           # no lettering in the footage
                    t0 = start_time(plan, shots, k)
                    plan["texts"].append(dict(text=(a.line1 or prof.get("title", {}).get("line1") or "BRAND"), box=e["box"],
                                              start=round(t0, 3), end=round(t0 + 2.5, 3), anim="type-on",
                                              ticks=[round(t0 + x, 3) for x in e["ticks"]], color="#FFFFFF", replace=not a.line1))
            sh["effect"] = [e for e in sh.get("effect") or [] if not (e["type"] == "text-reveal" and not e.get("src"))]
            if not sh["effect"]: sh.pop("effect")
        if not plan["texts"]: plan.pop("texts")
        if not (a.line1 or a.line2): plan["title"] = dict(line1="", line2="", pos=t.get("pos", "top"))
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
