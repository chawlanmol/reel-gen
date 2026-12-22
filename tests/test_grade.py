import importlib.util, os
spec = importlib.util.spec_from_file_location(
    "common", os.path.join(os.path.dirname(__file__), "..", "scripts", "common.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

PLAN = dict(reference_look=dict(mean=[140, 110, 90], std=[60, 55, 50], black=0.04,
                                white=0.96, contrast=0.24, saturation=0.45, warmth=0.08),
            look_strength=0.85)
STATS = dict(mean=[120, 115, 110], std=[45, 45, 45], black=0.0, white=1.0,
             saturation=0.30, warmth=0.01)

def test_grade_v2_chain():
    f = m.reference_look(PLAN, STATS)
    for part in ("curves=", "eq=saturation=", "colorbalance=", "lutrgb="):
        assert part in f, f

def test_no_reference_is_natural():
    assert m.reference_look({}, STATS) == "null"

def test_old_reference_json_still_works():
    f = m.reference_look(dict(reference_look=dict(mean=[128] * 3, std=[50] * 3)),
                         dict(mean=[120] * 3, std=[45] * 3))
    assert "lutrgb=" in f

if __name__ == "__main__":
    test_grade_v2_chain(); test_no_reference_is_natural(); test_old_reference_json_still_works()
    print("ok")
