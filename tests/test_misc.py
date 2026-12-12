import os, sys, numpy as np
"""Label-order check, .fcsv reading and RAS/LPS invariance of the regions.

    python tests/test_misc.py
"""
import tempfile
from harness import *
install_stubs()
sys.path.insert(0, REPO); import tmj_space_core as core
mod = load_module(REPO); L = make_logic(mod, {})
ok = []
# labels out of order are refused; non-standard labels pass
bad = FakeFiducials(np.zeros((6, 3)), ["AM_mesial", "Anterior", "AM_distal", "MP_mesial", "MP_distal", "Posterior"])
try: L.checkLandmarkLabels(bad); ok.append(("out-of-order labels refused", False))
except RuntimeError: ok.append(("out-of-order labels refused", True))
L.checkLandmarkLabels(FakeFiducials(np.zeros((6, 3)), [f"F-{i}" for i in range(6)])); ok.append(("generic labels accepted", True))
# .fcsv (Slicer 4.x style, RAS and LPS), labels shuffled -> reordered by label
P = np.arange(18, dtype=float).reshape(6, 3) + 0.5
order = [3, 0, 5, 1, 4, 2]
for cs, sign in [("0", 1), ("LPS", -1)]:
    path = os.path.join(tempfile.mkdtemp(), f"t_{cs}.fcsv")
    with open(path, "w") as h:
        h.write(f"# Markups fiducial file version = 4.11\n# CoordinateSystem = {cs}\n# columns = id,x,y,z,ow,ox,oy,oz,vis,sel,lock,label,desc,associatedNodeID\n")
        for i in order:
            p = P[i] * [sign, sign, 1]
            h.write(f"vtkMRMLMarkupsFiducialNode_{i},{p[0]},{p[1]},{p[2]},0,0,0,1,1,1,0,{core.LANDMARK_LABELS[i]},,\n")
    pts, space, labs = core.readLandmarks(path)
    ok.append((f"fcsv CoordinateSystem={cs}: reordered and converted", labs == core.LANDMARK_LABELS and np.allclose(core.convertSpace(pts, space, "RAS"), P)))
# assignRegions invariant to the RAS<->LPS flip (bitwise)
C, F, Pts = synthetic_joint(3)
from vtk.util.numpy_support import vtk_to_numpy
X = vtk_to_numpy(C.GetPoints().GetData())
r1, i1 = core.assignRegions(X, Pts); r2, i2 = core.assignRegions(X * np.array([-1, -1, 1], dtype=X.dtype), Pts * [-1, -1, 1])
ok.append(("region labels identical after RAS->LPS flip", np.array_equal(r1, r2) and i1 == i2))
for name, v in ok: print(("PASS " if v else "FAIL ") + name)
