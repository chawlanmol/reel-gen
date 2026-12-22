#!/usr/bin/env python3
"""Weekly reference-reel scout: find this week's best reels in the page's niche and read each one.

1. Instagram Graph API (official): top posts for each hashtag in scout.json; keep videos from the
   last N days, ranked by engagement (likes + 3 x comments). Reels already reported are skipped.
2. Download the shortlist straight from the API's video URL and run reference.py on each:
   song tempo, drops, number of cuts, pacing.
3. Write reports/<date>.md (the shortlist, with a ready reel-gen command for each) and
   reports/<date>.json, and remember what was reported in reports/seen.json.

Needs IG_ACCESS_TOKEN and IG_USER_ID (the Instagram Business/Creator account id) in the environment.

usage: scout.py [--config reel-scout/scout.json] [--out reel-scout/reports] [--work /tmp/reel-scout]
reference.py comes from the reel-gen scripts next to this folder.
"""
import argparse, datetime as dt, json, os, subprocess, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def graph(path, ver, **params):
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    url = f"https://graph.facebook.com/{ver}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=60) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        err = json.loads(e.read() or b"{}").get("error", {})
        raise SystemExit(f"Instagram API error on {path}: {err.get('message', e)}")

def find(cfg, uid, ver):
    """Videos from the hashtags' top posts, newest-week only, best first."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=cfg.get("days", 7))
    found = {}
    for tag in cfg["hashtags"]:
        ids = graph("ig_hashtag_search", ver, user_id=uid, q=tag).get("data", [])
        if not ids: continue
        media = graph(f"{ids[0]['id']}/top_media", ver, user_id=uid, limit=50,
                      fields="id,media_type,permalink,caption,like_count,comments_count,timestamp,media_url").get("data", [])
        for m in media:
            if m.get("media_type") != "VIDEO" or not m.get("media_url"): continue
            ts = m.get("timestamp")
            if ts and dt.datetime.fromisoformat(ts.replace("+0000", "+00:00")) < since: continue
            m["score"] = m.get("like_count", 0) + 3 * m.get("comments_count", 0)
            m.setdefault("tags", []).append(tag)
            if m["id"] in found: found[m["id"]]["tags"].append(tag)
            else: found[m["id"]] = m
        print(f"#{tag}: {len(media)} top posts", flush=True)
    return sorted(found.values(), key=lambda m: -m["score"])

def analyse(m, work):
    """Download the reel and run reference.py on it. Returns its reference.json, or None."""
    d = os.path.join(work, m["id"]); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "reel.mp4")
    try:
        urllib.request.urlretrieve(m["media_url"], f)
    except Exception as e:
        print("  download failed:", e); return None
    profile = os.path.join(ROOT, "..", "brand-profile.json")
    cmd = [sys.executable, os.path.join(ROOT, "..", "scripts", "reference.py"), f, "--work", d]
    if os.path.exists(profile): cmd += ["--profile", profile]
    r = subprocess.run(cmd, capture_output=True, text=True)
    p = os.path.join(d, "reference.json")
    if r.returncode or not os.path.exists(p):
        print("  analysis failed:", r.stderr[-300:]); return None
    return json.load(open(p))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "scout.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "reports")); ap.add_argument("--work", default="/tmp/reel-scout")
    ap.add_argument("--footage", help="footage.json from scripts/footage_profile.py: rank by fit to this footage")
    ap.add_argument("--analyse-top", type=int, default=25, help="candidates to analyse when --footage is given")
    a = ap.parse_args()
    for k in ("IG_ACCESS_TOKEN", "IG_USER_ID"):
        if not os.environ.get(k): sys.exit(f"{k} is not set (see references/instagram-api.md)")
    cfg = json.load(open(a.config)); ver = cfg.get("graph_version", "v22.0")
    os.makedirs(a.out, exist_ok=True)
    seen_p = os.path.join(a.out, "seen.json")
    seen = set(json.load(open(seen_p))) if os.path.exists(seen_p) else set()
    cands = [m for m in find(cfg, os.environ["IG_USER_ID"], ver) if m["id"] not in seen]
    print(f"{len(cands)} new videos from the last {cfg.get('days', 7)} days")
    footage = json.load(open(a.footage)) if a.footage else None
    limit = a.analyse_top if footage else cfg.get("shortlist", 10)
    picks = []
    for m in cands:
        if len(picks) >= limit: break
        print("analysing", m["permalink"], flush=True)
        ref = analyse(m, a.work)
        if not ref: continue
        dur = ref.get("duration", 0)
        if not cfg.get("min_seconds", 0) <= dur <= cfg.get("max_seconds", 999): continue
        shots = ref.get("shots", [])
        cats = {}
        for sh in shots:
            if sh.get("category"): cats[sh["category"]] = cats.get(sh["category"], 0) + 1
        if footage:
            why = match.hard_reject(ref, footage, cfg.get("min_seconds", 6), cfg.get("max_seconds", 40))
            if why: print("  skip (fit):", why); continue
            fit, parts = match.fit_score(ref, footage, cfg.get("match_weights"))
            m["fit"], m["fit_parts"] = fit, parts
        m["analysis"] = dict(seconds=round(dur, 1), shots=len(shots), tempo=ref.get("tempo"),
                             categories=dict(sorted(cats.items(), key=lambda kv: -kv[1])),
                             avg_shot=round(dur / max(1, len(shots)), 2), drops=len(ref.get("drops", [])),
                             holds=sum(1 for s in shots if s.get("beats", 0) >= 3), has_song=bool(ref.get("audio")))
        picks.append(m)
    if footage:   # fit decides, popularity breaks ties
        top = max((m["score"] for m in picks), default=0)
        for m in picks: m["final"] = match.final_score(m["fit"], m["score"], top)
        picks.sort(key=lambda m: -m["final"])
        picks = picks[:cfg.get("shortlist", 10)]
    day = dt.date.today().isoformat()
    json.dump([{k: v for k, v in m.items() if k != "media_url"} for m in picks],
              open(os.path.join(a.out, f"{day}.json"), "w"), indent=1)
    lines = [f"# Reference reels, week of {day}", "",
             f"{len(picks)} reels from #{', #'.join(cfg['hashtags'])}, ranked by likes + 3 x comments.", ""]
    for i, m in enumerate(picks, 1):
        an = m["analysis"]
        cap = " ".join((m.get("caption") or "").split())[:140]
        pace = "fast cuts" if an["avg_shot"] < 1.2 else "medium pace" if an["avg_shot"] < 2.5 else "slow, long holds"
        lines += [f"## {i}. {m['permalink']}",
                  f"- {m.get('like_count', '?')} likes, {m.get('comments_count', '?')} comments · #{', #'.join(m['tags'])}",
                  f"- {an['seconds']} s, {an['shots']} shots ({pace}, {an['avg_shot']} s each), "
                  + (f"song {an['tempo']} BPM, {an['drops']} drop(s)" if an["has_song"] else "no music")
                  + (f", {an['holds']} long hold(s)" if an["holds"] else ""),
                  f"- Shows: {', '.join(f'{k} x{v}' for k, v in an.get('categories', {}).items()) or 'uncategorised'}",
                  (f"- Fit to your footage: {m['fit']:.2f} " +
                   " ".join(f"{k} {v:.2f}" for k, v in m["fit_parts"].items())) if m.get("fit") is not None else "- Fit: not scored (no --footage)",
                  f"- Caption: {cap}" if cap else "- No caption",
                  f"- Make it: `reel-gen: make a reel like {m['permalink']} from <footage folder>`", ""]
    open(os.path.join(a.out, f"{day}.md"), "w").write("\n".join(lines))
    json.dump(sorted(seen | {m["id"] for m in picks}), open(seen_p, "w"))
    print("wrote", os.path.join(a.out, f"{day}.md"))

if __name__ == "__main__":
    main()
