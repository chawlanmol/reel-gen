import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "reel-scout", "scripts"))
from match import fit_score, hard_reject, final_score

FOOTAGE = dict(categories={"pouring": 8.0, "grinding": 6.0, "brewing": 5.0, "beans": 3.0},
               usable_windows=10, usable_scenes=8, usable_seconds=30.0, avg_window=3.0)

def ref(cats, dur=15.0, audio=True, drops=(4,)):
    return dict(duration=dur, audio="x.m4a" if audio else None, tempo=120 if audio else None,
                drops=list(drops),
                shots=[dict(category=c, probs={c: 0.9}, seconds=dur / len(cats)) for c in cats])

GOOD = ref(["beans", "grinding", "brewing", "pouring", "pouring"])
BAD = ref(["cafe", "people", "food", "sipping", "cafe"])          # footage has none of these
TALKING = ref(["people"] * 2, dur=30.0, audio=False, drops=())

def test_good_fits_better_than_bad():
    g, gb = fit_score(GOOD, FOOTAGE); b, bb = fit_score(BAD, FOOTAGE)
    assert g > 0.8 and b < 0.6 and gb["category"] > bb["category"]

def test_hard_rejects():
    assert hard_reject(GOOD, FOOTAGE) is None
    assert "under half" in hard_reject(BAD, FOOTAGE)
    assert hard_reject(TALKING, FOOTAGE) is not None
    assert hard_reject(ref(["pouring"] * 5, dur=90.0), FOOTAGE) is not None

def test_too_many_shots_penalised():
    many = ref(["pouring"] * 20)
    _, parts = fit_score(many, FOOTAGE)
    assert parts["shot_count"] < 0.7

def test_final_score_popularity_only_breaks_ties():
    assert final_score(0.9, 10, 10000) > final_score(0.4, 10000, 10000)

if __name__ == "__main__":
    test_good_fits_better_than_bad(); test_hard_reject = test_hard_rejects; test_hard_rejects()
    test_too_many_shots_penalised(); test_final_score_popularity_only_breaks_ties(); print("ok")
