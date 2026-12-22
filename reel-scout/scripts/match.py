"""Footage-first fit scoring: does this trending reel fit the user's raw footage?

Pure functions, no network. Inputs are dicts already produced by the pipeline:
  ref     reference.json from scripts/reference.py (shots with category/probs,
          duration, tempo/audio, drops)
  footage footage.json from scripts/footage_profile.py (quality-weighted usable
          seconds per category, usable windows/scenes/seconds)

fit_score returns (score 0-1, breakdown dict). hard_reject returns a reason
string or None. Popularity is blended by the caller (scout/rank), not here:
fit decides, engagement breaks ties.
"""

WEIGHTS = dict(category=0.45, shot_count=0.20, duration=0.15, pace=0.10, structure=0.10)

def _coverage(ref, footage):
    """Share of reference shots the footage can actually cover, prob-weighted.
    First (hook) and last (payoff) shots count double: they are what viewers remember."""
    cats = footage.get("categories") or {}
    shots = ref.get("shots") or []
    if not shots or not cats: return 0.0
    total = got = 0.0
    for i, s in enumerate(shots):
        w = 2.0 if i in (0, len(shots) - 1) and len(shots) > 1 else 1.0
        probs = s.get("probs") or ({s["category"]: 1.0} if s.get("category") else {})
        cover = sum(float(p) for name, p in probs.items() if cats.get(name, 0) >= 1.0)
        # a category with only a sliver of usable footage covers partially
        cover += sum(float(p) * min(1.0, cats.get(name, 0)) for name, p in probs.items()
                     if 0 < cats.get(name, 0) < 1.0)
        got += w * min(1.0, cover); total += w
    return got / total if total else 0.0

def fit_score(ref, footage, weights=None):
    w = {**WEIGHTS, **(weights or {})}
    shots = ref.get("shots") or []
    dur = float(ref.get("duration") or 0)
    scenes = max(1, int(footage.get("usable_scenes") or footage.get("usable_windows") or 1))
    usable = float(footage.get("usable_seconds") or 0)

    category = _coverage(ref, footage)
    # more reference shots than distinct footage scenes = repeats, the cheap-copy feel
    shot_count = 1.0 if len(shots) <= scenes else max(0.0, 1.0 - (len(shots) - scenes) / max(1, len(shots)))
    # footage seconds vs reference seconds at sane speeds (0.5x-1.5x)
    if dur <= 0 or usable <= 0: duration = 0.0
    elif usable >= dur: duration = 1.0
    else: duration = max(0.0, usable / dur)          # needs reuse / heavy slow-mo below 1
    avg_shot = dur / len(shots) if shots else 0
    avg_window = float(footage.get("avg_window") or 3.0)
    pace = 1.0 if avg_shot <= avg_window else max(0.0, 1.0 - (avg_shot - avg_window) / avg_window)
    structure = 0.0
    if ref.get("audio") or ref.get("tempo"): structure += 0.5     # cut-to-music exists
    if len(shots) >= 4: structure += 0.3
    if ref.get("drops"): structure += 0.2

    parts = dict(category=round(category, 3), shot_count=round(shot_count, 3),
                 duration=round(duration, 3), pace=round(pace, 3), structure=round(structure, 3))
    score = sum(w[k] * parts[k] for k in w) / sum(w.values())
    return round(score, 4), parts

def hard_reject(ref, footage, min_seconds=6, max_seconds=40):
    """SKILL.md auto-mode criteria, encoded. Returns reason or None."""
    shots = ref.get("shots") or []
    dur = float(ref.get("duration") or 0)
    if not (ref.get("audio") or ref.get("tempo")): return "no music/beat to cut to"
    if len(shots) < 4: return f"only {len(shots)} shots"
    if not min_seconds <= dur <= max_seconds: return f"{dur:.0f}s outside {min_seconds}-{max_seconds}s"
    if _coverage(ref, footage) < 0.5: return "footage covers under half its shots"
    return None

def final_score(fit, engagement, max_engagement):
    """0.7 fit + 0.3 normalised popularity."""
    pop = (engagement / max_engagement) if max_engagement else 0.0
    return round(0.7 * fit + 0.3 * min(1.0, pop), 4)
