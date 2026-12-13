"""Test harness: run the module's Logic outside 3D Slicer, with the GUI and scene stubbed out.

Only display, rendering and scene bookkeeping are replaced; every numerical line of
runStep1/2/3 executes as written in the module file under test.
"""
import importlib.util, json, os, sys, types
from unittest.mock import MagicMock
import numpy as np, vtk

def install_stubs():
    for name in ["qt", "ctk"]:
        sys.modules[name] = MagicMock()
    slicer = types.ModuleType("slicer")
    slm = types.ModuleType("slicer.ScriptedLoadableModule")
    class _Base:
        def __init__(self, *a, **k): pass
    slm.ScriptedLoadableModule = _Base
    slm.ScriptedLoadableModuleWidget = _Base
    slm.ScriptedLoadableModuleLogic = _Base
    slm.ScriptedLoadableModuleTest = _Base
    slm.__all__ = ["ScriptedLoadableModule", "ScriptedLoadableModuleWidget",
                   "ScriptedLoadableModuleLogic", "ScriptedLoadableModuleTest"]
    util = types.ModuleType("slicer.util")
    class VTKObservationMixin:
        def __init__(self, *a, **k): pass
    util.VTKObservationMixin = VTKObservationMixin
    class MRMLNodeNotFoundException(Exception): pass
    util.MRMLNodeNotFoundException = MRMLNodeNotFoundException
    util.saveNode = save_markups_like_slicer
    slicer.util = util
    slicer.ScriptedLoadableModule = slm
    slicer.mrmlScene = MagicMock(); slicer.app = MagicMock(); slicer.modules = MagicMock()
    sys.modules["slicer"] = slicer
    sys.modules["slicer.ScriptedLoadableModule"] = slm
    sys.modules["slicer.util"] = util

class FakeStorage:
    def __init__(self, f): self.f = f
    def GetFileName(self): return self.f

class FakeModel:
    def __init__(self, name, poly=None, fileName=""):
        self.name, self.poly, self.fileName = name, poly, fileName
    def GetPolyData(self): return self.poly
    def SetAndObservePolyData(self, p): self.poly = p
    def GetName(self): return self.name
    def GetStorageNode(self): return FakeStorage(self.fileName) if self.fileName else None
    def GetParentTransformNode(self): return None
    def GetDisplayNode(self): return MagicMock()

class FakeFiducials:
    def __init__(self, pts, labels):
        self.pts = [list(map(float, p)) for p in pts]; self.labels = list(labels)
    def GetNumberOfControlPoints(self): return len(self.pts)
    def GetNthControlPointPositionWorld(self, i, p): p[:] = self.pts[i]
    def GetNthControlPointLabel(self, i): return self.labels[i]
    def GetParentTransformNode(self): return None

def save_markups_like_slicer(node, path):
    """Markups JSON as 3D Slicer 5 writes it (LPS coordinates)."""
    cps = []
    for i, (p, l) in enumerate(zip(node.pts, node.labels), start=1):
        cps.append({"id": str(i), "label": l, "description": "", "associatedNodeID": "",
                    "position": [-p[0], -p[1], p[2]], "orientation": [-1.0, -0.0, -0.0, -0.0, -1.0, -0.0, 0.0, 0.0, 1.0],
                    "selected": True, "locked": False, "visibility": True, "positionStatus": "defined"})
    doc = {"@schema": "https://raw.githubusercontent.com/slicer/slicer/main/Modules/Loadable/Markups/Resources/Schema/markups-schema-v1.0.3.json#",
           "markups": [{"type": "Fiducial", "coordinateSystem": "LPS", "coordinateUnits": "mm",
                        "locked": False, "fixedNumberOfControlPoints": False, "labelFormat": "%N-%d",
                        "lastUsedControlPointNumber": len(cps), "controlPoints": cps, "measurements": []}]}
    with open(path, "w") as h: json.dump(doc, h, indent=4)
    return True

def load_module(folder):
    for m in ["ATMJointSpaceAnalyzer", "tmj_space_core"]:
        sys.modules.pop(m, None)
    sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("ATMJointSpaceAnalyzer", os.path.join(folder, "ATMJointSpaceAnalyzer.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    sys.path.remove(folder)
    return mod

def make_logic(mod, scene):
    L = mod.ATMJointSpaceAnalyzerLogic()
    def getNode(name):
        if name not in scene: raise sys.modules["slicer"].util.MRMLNodeNotFoundException(name)
        return scene[name]
    def createOrGet(name):
        scene.setdefault(name, FakeModel(name)); return scene[name]
    L.getNode = getNode; L.createOrGetModelNode = createOrGet
    for m in ["setModelDisplay", "setModelDisplayWithColorNode", "forceRender", "createLineMarkup",
              "showOnlyNodes", "showOnlyFinalComparison", "createOrUpdateDiscreteDistanceColorNode",
              "createOrUpdateDiscreteReferenceComparisonColorNode", "addOrUpdateColorLegend"]:
        setattr(L, m, MagicMock())
    L.captureStandardViews = lambda *a, **k: []
    return L

def run_module(folder, condyle, fossa, pts, labels, export="", files=("", ""), **kw2):
    mod = load_module(folder)
    scene = {"C": FakeModel("C", condyle, files[0]), "F": FakeModel("F", fossa, files[1])}
    L = make_logic(mod, scene)
    L.runStep1(scene["C"], scene["F"], cutoffMm=5.0, exportFolder=export)
    fid = FakeFiducials(pts, labels)
    s2 = L.runStep2("CondyleFiltered_lt5mm", fid, **({"exportFolder": export, **kw2} if export or kw2 else {}))
    s3 = L.runStep3("Condyle_AP_Manual_6pts", {1: 2.1, 2: 2.5, 3: 1.3}, exportFolder=export)
    regionRows = L.lastStep3Data.get("region_rows") or L.lastStep3Data.get("pole_rows")
    return mod, L, s2, s3, regionRows

def synthetic_joint(seed=0, res=180):
    rng = np.random.default_rng(seed)
    def ellipsoid(radii, center, res):
        s = vtk.vtkSphereSource(); s.SetRadius(1.0); s.SetThetaResolution(res); s.SetPhiResolution(res); s.Update()
        t = vtk.vtkTransform(); t.Translate(*center); t.Scale(*radii)
        f = vtk.vtkTransformPolyDataFilter(); f.SetInputData(s.GetOutput()); f.SetTransform(t); f.Update()
        out = vtk.vtkPolyData(); out.DeepCopy(f.GetOutput()); return out
    a = rng.uniform(0.9, 1.1, 3)
    condyle = ellipsoid((9 * a[0], 8 * a[1], 6 * a[2]), (0, 0, 0), res)
    fossa = ellipsoid((12, 11, 9), (rng.uniform(-.5, .5), rng.uniform(-1, 1), rng.uniform(.5, 1.5)), res // 2)
    pts = np.array([[0, 7.2, 2.5], [-6, 2.4, 3.0], [6, 2.6, 3.2], [-6, -2.5, 3.1], [6, -2.4, 2.9], [0, -7.1, 2.4]])
    pts = pts + rng.normal(0, 0.3, pts.shape)
    return condyle, fossa, pts


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def checkout_version(tag, dest):
    """Write the module and core of an earlier tag into `dest` (needs git)."""
    import subprocess
    os.makedirs(dest, exist_ok=True)
    for f in ["ATMJointSpaceAnalyzer.py", "tmj_space_core.py"]:
        r = subprocess.run(["git", "-C", REPO, "show", f"{tag}:{f}"], capture_output=True)
        if r.returncode == 0:
            open(os.path.join(dest, f), "wb").write(r.stdout)
    return dest
