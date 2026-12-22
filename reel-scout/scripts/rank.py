#!/usr/bin/env python3
"""Rank reel links collected from Instagram hashtag pages into a weekly report.

Input: a text file, one line per hashtag: `<hashtag> <link or shortcode> <link or shortcode> ...`
1. Post date comes from the shortcode itself (no network), so old posts are dropped first.
2. yt-dlp reads each recent reel's account, likes, comments, length and caption (public posts, no login).
3. Ranked by likes + 3 x comments; reels already reported (reports/seen.json) are skipped.
Writes reports/<date>.md and updates reports/seen.json.

usage: rank.py links.txt [--days 14] [--top 12] [--out reel-scout/reports]
"""
import argparse, datetime as dt, json, os, re, shutil, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match
A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
SKIP = re.compile(r"\b(cat|dog|pet|puppy|kitten|interview|podcast)\b", re.I)

def posted(code):
    n = 0
    for c in code[:11]: n = n * 64 + A.index(c)
    return dt.datetime.fromtimestamp(((n >> 23) + 1314220021721) / 1000)

def code_of(x):
    m = re.search(r"/(?:p|reel|reels)/([A-Za-z0-9_-]+)", x)
    return m.group(1) if m else x.strip("/")

def ytdlp():
    venv = os.path.join(ROOT, "..", ".venv", "bin", "yt-dlp")
    return venv if os.path.exists(venv) else shutil.which("yt-dlp") or sys.exit("yt-dlp not found")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("links"); ap.add_argument("--days", type=int, default=14); ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--out", default=os.path.join(ROOT, "reports"))
    ap.add_argument("--footage", help="footage.json: analyse top candidates and re-rank by fit")
    ap.add_argument("--analyse-top", type=int, default=15)
    ap.add_argument("--work", default="/tmp/reel-scout-rank")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    seen_p = os.path.join(a.out, "seen.json")
    seen = set(json.load(open(seen_p))) if os.path.exists(seen_p) else set()
    since = dt.datetime.now() - dt.timedelta(days=a.days)
    reels = {}
    for line in open(a.links):
        tag, *items = line.split()
        for x in items:
            c = code_of(x)
            if c in seen or posted(c) < since: continue
            reels.setdefault(c, {"code": c, "date": posted(c), "tags": []})["tags"].append(tag)
    print(f"{len(reels)} new reels from the last {a.days} days; reading likes and length", flush=True)
    urls = [f"https://www.instagram.com/p/{c}/" for c in reels]
    r = subprocess.run([ytdlp(), "-j", "--skip-download", "--ignore-errors", "--no-playlist", *urls], capture_output=True, text=True)
    for l in r.stdout.splitlines():
        d = json.loads(l)
        c = code_of(d.get("webpage_url") or d.get("original_url") or "")
        if c in reels and "likes" not in reels[c]:
            reels[c].update(account=d.get("channel") or d.get("uploader"), likes=d.get("like_count") or 0,
                            comments=d.get("comment_count") or 0, seconds=d.get("duration"),
                            caption=" ".join((d.get("description") or "").split()))
    picks = [m for m in reels.values() if "likes" in m and not SKIP.search(m["caption"])]
    picks.sort(key=lambda m: -(m["likes"] + 3 * m["comments"]))
    if a.footage:
        footage = json.load(open(a.footage))
        profile = os.path.join(ROOT, "..", "brand-profile.json")
        scored = []
        for m in picks[:a.analyse_top]:
            d = os.path.join(a.work, m["code"]); os.makedirs(d, exist_ok=True)
            cmd = [sys.executable, os.path.join(ROOT, "..", "scripts", "reference.py"),
                   f"https://www.instagram.com/p/{m['code']}/", "--work", d]
            if os.path.exists(profile): cmd += ["--profile", profile]
            r = subprocess.run(cmd, capture_output=True, text=True)
            rp = os.path.join(d, "reference.json")
            if r.returncode or not os.path.exists(rp):
                print("  analysis failed", m["code"], r.stderr[-200:]); continue
            ref = json.load(open(rp))
            why = match.hard_reject(ref, footage)
            if why: print("  skip (fit)", m["code"], why); continue
            m["fit"], m["fit_parts"] = match.fit_score(ref, footage)
            scored.append(m)
        top = max((m["likes"] + 3 * m["comments"] for m in scored), default=0)
        for m in scored: m["final"] = match.final_score(m["fit"], m["likes"] + 3 * m["comments"], top)
        picks = sorted(scored, key=lambda m: -m["final"])[:a.top]
    else:
        picks = picks[:a.top]
    day = dt.date.today().isoformat()
    lines = [f"# Trending coffee reels, week of {day}", "",
             f"Top posts from #{', #'.join(sorted({t for m in picks for t in m['tags']}))}, "
             f"posted in the last {a.days} days, ranked by likes + 3 x comments.", ""]
    for i, m in enumerate(picks, 1):
        ln = f" · {round(m['seconds'])} s" if m.get("seconds") else ""
        lines += [f"{i}. {m['caption'][:70] or 'No caption'} (@{m['account']})",
                  f"   {m['likes']:,} likes · {m['comments']:,} comments · {m['date']:%b %d}{ln} · #{', #'.join(m['tags'])}",
                  (f"   fit {m['fit']:.2f} (" + " ".join(f"{k} {v:.2f}" for k, v in m["fit_parts"].items()) + ")")
                  if m.get("fit") is not None else "   fit: not scored",
                  f"   https://www.instagram.com/p/{m['code']}/", ""]
    lines.append("To make one: open Claude Code in reel-gen and say: reel-gen: make a reel like <reel link> from <footage folder>")
    out = os.path.join(a.out, f"{day}.md")
    open(out, "w").write("\n".join(lines) + "\n")
    json.dump(sorted(seen | {m["code"] for m in picks}), open(seen_p, "w"))
    print("\n".join(lines)); print("\nwrote", out)

if __name__ == "__main__":
    main()
