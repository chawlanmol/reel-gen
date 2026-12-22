#!/usr/bin/env python3
"""Reference reel + raw footage in, a recommended storyboard out. One command.

  1. reference.py  song beats, drops and the reference's edit (cuts, beats per shot, what each shows)
  2. analyze.py    score, dedupe and label every clip (in any order, any number of folders)
  3. autoplan.py   pick and order the best footage onto the reference's structure and beats
  4. storyboard.py the editable storyboard page

usage: auto.py --work WORK --reference REEL_LINK_OR_FILE [--preset coffee-asmr] [--project NAME]
               [--line1 TEXT] [--line2 TEXT] [--profile brand-profile.json] [--cookies-from-browser chrome]
               footage_file_or_folder ...
Without --reference the reel uses the profile's duration and the preset's pacing (no song: steady beat).
Re-running is cheap: footage analysis is cached per clip, and the reference is reused if unchanged.
"""
import argparse, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load

def step(name, *args):
    print(f"\n== {name}", flush=True)
    r = subprocess.run([sys.executable, os.path.join(HERE, name)] + [str(x) for x in args])
    if r.returncode: sys.exit(f"{name} failed")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True); ap.add_argument("--reference")
    ap.add_argument("--profile", default=os.path.join(os.path.dirname(HERE), "brand-profile.json"))
    ap.add_argument("--preset"); ap.add_argument("--project", default="Reel")
    ap.add_argument("--line1"); ap.add_argument("--line2"); ap.add_argument("--cookies-from-browser", dest="cookies")
    ap.add_argument("footage", nargs="+")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    ref = os.path.join(a.work, "reference.json")
    if a.reference:
        old = load(ref) if os.path.exists(ref) else {}
        if not (old.get("source") == a.reference and old.get("version", 1) >= 2):     # v2 = with the style analysis
            step("reference.py", a.reference, "--work", a.work, "--profile", a.profile,
                 *(["--cookies-from-browser", a.cookies] if a.cookies else []))
        else: print("== reference.py: reusing", ref)
    elif os.path.exists(ref):
        os.rename(ref, ref + ".old")                      # a new reel without a reference: don't reuse the old one
    step("analyze.py", "--work", a.work, "--profile", a.profile, *a.footage)
    step("footage_profile.py", "--work", a.work)   # footage.json: what a reference must fit
    extra = [x for k, v in (("--preset", a.preset), ("--line1", a.line1), ("--line2", a.line2)) if v is not None for x in (k, v)]
    step("autoplan.py", "--work", a.work, "--profile", a.profile, "--project", a.project, *extra)
    step("storyboard.py", os.path.join(a.work, "plan.json"), "--work", a.work, "--out", os.path.join(a.work, "storyboard.html"))
    print(f"\nLook at: {os.path.join(a.work, 'reference_sheet.jpg')} and {os.path.join(a.work, 'sheets')}/"
          f"\nPlan: {os.path.join(a.work, 'plan.json')}\nStoryboard: {os.path.join(a.work, 'storyboard.html')}")

if __name__ == "__main__":
    main()
