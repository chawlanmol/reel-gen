#!/usr/bin/env python3
"""The story: what happens in the footage, in an order that makes sense, before any shot is picked.

A reel of a process (making a drink, opening a cafe, a recipe) must follow that process: the bag is shown
before it's opened, the beans are ground before they're brewed, the glass gets ice before the coffee goes
in, the topping comes last. The order the clips were filmed in is the first guide, but filming has mistakes
(a retake, a shot grabbed later), so logic wins over filming order.

  story.py sheet  --work WORK      every clip in filming order, a frame every second, with its capture time:
                                   WORK/story/timeline_N.jpg + WORK/story/clips.json. Claude reads them and
                                   writes WORK/story.json (format below).
  story.py check  --work WORK      validates story.json and prints it next to the filming order, flagging
                                   every step that goes against filming order (each needs a reason).
  story.py verify --work WORK --video REEL.mp4
                                   WORK/story/final_N.jpg: every shot of the rendered reel, a frame every
                                   0.25 s, captioned with the step it should show. Claude reads it and confirms
                                   each shot shows its action completely and the order makes sense.

story.json:
{"story": "one line: what the reel shows, start to finish",
 "steps": [
   {"what": "The bag of coffee beans on the counter", "file": "IMG_9202 2.mov", "in": 0.0, "out": 3.5,
    "complete": "bag fully in frame", "optional": false},
   {"what": "Opening the bag", "file": "IMG_9205.MOV", "in": 4.0, "out": 11.0,
    "complete": "bag is open", "why_order": "filmed before the bag shot, but you can't open it before showing it"},
   ...
   {"what": "Finished drink, first sip", "file": "IMG_9219.mov", "in": 0.0, "out": 6.2, "payoff": true}]}
in/out: where the action starts and where it is COMPLETE (seconds in the clip; photos 0/0).
optional: true for steps that can be dropped when the reference has fewer shots than steps.
why_order: required when a step comes before a step that was filmed earlier.
shots: optional, how many of the reference's shots the step takes (all steps or none; they must add up to the
       reference's shot count): puts each action on the reference shots that show the same kind of moment.
sound: optional, and only when the user asks for the stock library (they judged it "very low standard" on
       SmglrBeans): a kind from sounds/library.json (pour, drip, beans, grounds, mugpour, bag, swirl, sip, clink).
       When any step names one, every clip's own sound is muted and sfx.py lays those recordings on the actions. Name one only where the picture shows what makes it (no grinding sound on
       a grinder nobody turns). sound_span: [from, to] seconds in the clip where it's heard (only while the kettle
       pours); sound_at: the second of a one-off hit (sip, clink).
"""
import argparse, datetime as dt, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import load, save

def capture_time(path, photo):
    """Local capture time (datetime) of a clip or photo, or None."""
    try:
        if not photo:
            tags = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", path],
                                             capture_output=True, text=True).stdout)["format"].get("tags", {})
            v = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
            if v: return dt.datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone()
        else:
            from PIL import Image
            ex = Image.open(path).getexif()
            v = ex.get_ifd(0x8769).get(36867) or ex.get(306)
            if v: return dt.datetime.strptime(v, "%Y:%m:%d %H:%M:%S").astimezone()
    except Exception:
        pass
    out = subprocess.run(["mdls", "-raw", "-name", "kMDItemContentCreationDate", path], capture_output=True, text=True).stdout.strip()
    try: return dt.datetime.strptime(out, "%Y-%m-%d %H:%M:%S %z").astimezone()
    except ValueError: return dt.datetime.fromtimestamp(os.path.getmtime(path)).astimezone() if os.path.exists(path) else None

def clips(work):
    """Footage in filming order: [{name, path, photo, duration, taken}]."""
    out = []
    for c in load(os.path.join(work, "clips.json")):
        if c.get("dup_of"): continue
        name = c.get("name") or os.path.basename(c["path"])
        path = c["path"]
        if not os.path.isabs(path):            # stored relative to the folder the pipeline ran in
            path = next((q for q in (os.path.join(os.path.dirname(os.path.abspath(work)), path), os.path.join(work, path),
                                     os.path.abspath(path)) if os.path.exists(q)), path)
        out.append(dict(name=name, path=path, photo=bool(c.get("photo")), duration=float(c.get("duration") or 0),
                        taken=capture_time(path, c.get("photo"))))
    # photos converted to JPG lose their capture time: take it from the original next to the videos
    dirs = {os.path.dirname(c["path"]) for c in out if not c["photo"]}
    for c in out:
        if not c["photo"]: continue
        stem = os.path.splitext(c["name"])[0]
        for d in dirs:
            for ext in (".HEIC", ".heic", ".JPG", ".jpg", ".jpeg", ".PNG", ".png"):
                q = os.path.join(d, stem + ext)
                if os.path.exists(q) and q != c["path"]:
                    c["taken"] = capture_time(q, True) or c["taken"]; c["original"] = q; break
    out.sort(key=lambda c: (c["taken"] or dt.datetime.max.astimezone(), c["name"]))
    return out

def frame(path, t, w, h):
    from PIL import Image
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", path, "-frames:v", "1",
                        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return Image.frombytes("RGB", (w, h), r) if len(r) == w * h * 3 else Image.new("RGB", (w, h), (40, 40, 40))

def rows_to_pages(rows, out_prefix, tw, th, per_page=6, max_cols=16):
    """rows: [(title, [(label, PIL image)])] -> out_prefix_N.jpg pages; returns the paths."""
    from PIL import Image, ImageDraw
    paths = []
    for p in range(0, len(rows), per_page):
        chunk = rows[p:p + per_page]
        lines = []
        for title, cells in chunk:
            for k in range(0, max(1, len(cells)), max_cols):
                lines.append((title if k == 0 else "", cells[k:k + max_cols]))
        W, LH = 150 + max_cols * (tw + 4), th + 18
        img = Image.new("RGB", (W, len(lines) * LH + 6), (18, 18, 18))
        d = ImageDraw.Draw(img)
        for r, (title, cells) in enumerate(lines):
            y = 4 + r * LH
            for i, part in enumerate(title.split("\n")): d.text((6, y + 4 + 13 * i), part, fill=(235, 200, 120) if i == 0 else (190, 190, 190))
            for c, (lab, im) in enumerate(cells):
                x = 150 + c * (tw + 4)
                img.paste(im, (x, y)); d.text((x + 2, y + th + 3), lab, fill=(160, 160, 160))
        path = f"{out_prefix}_{p // per_page + 1}.jpg"
        img.save(path, quality=85); paths.append(path)
    return paths

def sheet(work):
    cl = clips(work)
    os.makedirs(os.path.join(work, "story"), exist_ok=True)
    tw, th, rows = 96, 170, []
    for c in cl:
        step = 0.5 if c["duration"] < 8 else 1.0
        ts = [0.0] if c["photo"] else [round(i * step, 2) for i in range(int(c["duration"] / step) + 1) if i * step < c["duration"] - 0.05]
        taken = c["taken"].strftime("%H:%M:%S") if c["taken"] else "?"
        length = "photo" if c["photo"] else "%.1fs" % c["duration"]
        rows.append((f"{c['name']}\n{taken}\n{length}",
                     [(f"{t:g}s", frame(c["path"], t, tw, th)) for t in ts]))
    paths = rows_to_pages(rows, os.path.join(work, "story", "timeline"), tw, th)
    save([dict(c, taken=c["taken"].isoformat() if c["taken"] else None) for c in cl], os.path.join(work, "story", "clips.json"))
    print("filming order:")
    for c in cl:
        length = "photo" if c["photo"] else "%.1fs" % c["duration"]
        print(f"  {c['taken'].strftime('%H:%M:%S') if c['taken'] else '?':>8}  {c['name']:<18} {length}")
    print("look at:", *paths)
    print("then write", os.path.join(work, "story.json"), "(see story.py for the format) and run story.py check")

def resolve(work, name):
    for c in load(os.path.join(work, "story", "clips.json")):
        if name in (c["name"], c["path"], os.path.basename(c["path"])) or os.path.splitext(c["name"])[0] == os.path.splitext(os.path.basename(name))[0]:
            return c
    return None

def check(work):
    st = load(os.path.join(work, "story.json"))
    steps, bad = st.get("steps") or [], []
    if not steps: sys.exit("story.json has no steps")
    taken = []
    for i, s in enumerate(steps, 1):
        c = resolve(work, s.get("file", ""))
        if not c: bad.append(f"step {i}: no clip named {s.get('file')!r}"); taken.append(None); continue
        s["_clip"] = c
        if not c["photo"]:
            if not (0 <= float(s.get("in", 0)) < float(s.get("out", 0)) <= c["duration"] + 0.05):
                bad.append(f"step {i}: in/out {s.get('in')}–{s.get('out')} outside the clip (0–{c['duration']:.2f}s)")
        taken.append((c["taken"] or "", float(s.get("in", 0))))
    for i in range(1, len(steps)):
        # a step placed out of filming order on purpose (with why_order, e.g. an opening hook from the end of
        # the process) doesn't count against the steps after it
        if taken[i] and any(taken[j] and taken[j] > taken[i] and not steps[j].get("why_order") for j in range(i)) \
                and not steps[i - 1].get("why_order") and not steps[i].get("why_order"):
            bad.append(f"step {i + 1} ({steps[i]['what']}) was filmed before an earlier step: add why_order, or reorder")
    if not any(s.get("payoff") for s in steps): bad.append("no step is marked payoff (the last shot should be the finished result)")
    elif not steps[-1].get("payoff"): bad.append("the payoff step should be last")
    print("story:", st.get("story", ""))
    for i, s in enumerate(steps, 1):
        c = s.get("_clip") or {}
        t = (c.get("taken") or "")[11:19]
        span = "photo" if c.get("photo") else f"{float(s.get('in', 0)):g}–{float(s.get('out', 0)):g}s"
        print(f"  {i:>2}. {s['what']:<44} {c.get('name', '?'):<16} {t:>8} {span:>12}" + ("  (optional)" if s.get("optional") else "")
              + (f"  [order: {s['why_order']}]" if s.get("why_order") else ""))
    if bad:
        print("PROBLEMS:"); [print("  -", b) for b in bad]; sys.exit(1)
    print("story OK")

def verify(work, video):
    plan = load(os.path.join(work, "plan.json"))
    from common import beat_time
    kept = [s for s in plan["shots"] if s.get("keep", True)]
    rows, b = [], 0.0
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout.strip() or 0)
    for k, s in enumerate(kept):
        t0 = beat_time(plan, b); b += float(s["beats"]); t1 = min(beat_time(plan, b), dur)
        ts = [t0 + 0.05 + i * 0.25 for i in range(int((t1 - t0 - 0.1) / 0.25) + 1)] or [t0]
        if len(ts) > 32: ts = [ts[int(i * (len(ts) - 1) / 31)] for i in range(32)]
        what = s.get("step") or s.get("label", "")
        rows.append((f"{k + 1}. {t0:.2f}s\n{what[:22]}\n{what[22:44]}", [(f"{t:.2f}", frame(video, t, 72, 128)) for t in ts]))
    paths = rows_to_pages(rows, os.path.join(work, "story", "final"), 72, 128, per_page=8, max_cols=16)
    print("look at:", *paths)
    print("for each shot: does it show its step, with the action complete (starts and finishes on screen)?\n"
          "does each shot follow from the one before (nothing used before it exists, nothing undone)? is the last the payoff?")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sheet", "check", "verify"]); ap.add_argument("--work", required=True); ap.add_argument("--video")
    a = ap.parse_args()
    if a.cmd == "sheet": sheet(a.work)
    elif a.cmd == "check": check(a.work)
    else: verify(a.work, a.video or sys.exit("--video needed"))

if __name__ == "__main__":
    main()
