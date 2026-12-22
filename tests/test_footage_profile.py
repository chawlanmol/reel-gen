import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from footage_profile import profile

SEG = [
    dict(clip="a", scene=0, start=0, end=3, score=0.9, category="pouring",
         probs={"pouring": 0.7, "brewing": 0.3}, reject=""),
    dict(clip="a", scene=1, start=3, end=6, score=0.8, category="grinding",
         probs={"grinding": 1.0}, reject=""),
    dict(clip="b", scene=0, start=0, end=3, score=0.9, category="cafe",
         probs={"cafe": 1.0}, reject="blurry"),                    # rejected: ignored
    dict(clip="b", scene=1, start=3, end=6, score=0.9, category="pouring",
         probs={"pouring": 1.0}, reject="", dup_of="a0"),          # duplicate: ignored
]

def test_profile_counts_only_usable():
    p = profile(SEG)
    assert p["usable_windows"] == 2 and p["usable_seconds"] == 6.0
    assert p["categories"]["pouring"] > 0 and "cafe" not in p["categories"]
    assert p["kind"] == "process" and p["preset_guess"] == "coffee-asmr"

def test_empty():
    p = profile([])
    assert p["usable_windows"] == 0 and p["categories"] == {}

if __name__ == "__main__":
    test_profile_counts_only_usable(); test_empty(); print("ok")
