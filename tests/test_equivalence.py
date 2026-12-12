import sys, math, numpy as np
"""v0.2.1 must return exactly what v0.2.0 returns (Steps 1-3) on the same meshes and landmarks.

    python tests/test_equivalence.py
"""
import tempfile
from harness import *
install_stubs()
V020 = checkout_version("v0.2.0", os.path.join(tempfile.mkdtemp(), "v020"))
LABELS = ["Anterior","AM_mesial","AM_distal","MP_mesial","MP_distal","Posterior"]

def same(a, b):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b

allok = True
for seed in range(8):
    C, F, P = synthetic_joint(seed)
    out = {}
    for tag, folder in [("v020", V020), ("new", REPO)]:
        mod, L, s2, s3, reg = run_module(folder, C, F, P, LABELS)
        out[tag] = (L.lastStep1Data["stats_rows"], L.lastStep1Data["distribution_rows"], s2,
                    L.lastStep3Data["overall_rows"], reg, L.lastStep3Data["region_distribution_rows"], s3["text"])
    names = ["step1 stats", "step1 dist", "step2", "step3 overall", "step3 regions", "step3 dist", "step3 text"]
    res = [same(a, b) for a, b in zip(out["v020"], out["new"])]
    allok &= all(res)
    print(seed, dict(zip(names, res)), "n per region:", s2["n_posterior"], s2["n_middle"], s2["n_anterior"], s2["n_excluded"])
print("ALL IDENTICAL" if allok else "DIFFERENCES FOUND")
