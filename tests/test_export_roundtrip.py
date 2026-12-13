import csv, glob, json, math, os, subprocess, sys
import numpy as np, vtk, openpyxl, pdfplumber
from vtk.util.numpy_support import vtk_to_numpy, numpy_to_vtk
"""Landmark export, reload, reports and batch_regions.py against the module; the
discretised batch descriptors must reproduce v0.1.0.

    python tests/test_export_roundtrip.py      (needs openpyxl, reportlab, pdfplumber)
"""
import tempfile
from harness import *
install_stubs()
sys.path.insert(0, REPO); import tmj_space_core as core
TMP = tempfile.mkdtemp()
V010 = checkout_version("v0.1.0", os.path.join(TMP, "v010"))
LABELS = core.LANDMARK_LABELS
ROOT = os.path.join(TMP, "cases")

def write_stl_lps(poly, path, header):
    pts = vtk_to_numpy(poly.GetPoints().GetData()).copy(); pts[:, :2] *= -1
    out = vtk.vtkPolyData(); out.DeepCopy(poly)
    p = vtk.vtkPoints(); p.SetData(numpy_to_vtk(pts, deep=True)); out.SetPoints(p)
    w = vtk.vtkSTLWriter(); w.SetFileName(path); w.SetFileTypeToBinary()
    if header: w.SetHeader(header)
    w.SetInputData(out); w.Write()

def read_stl_as_slicer(path):
    """What 3D Slicer puts in the scene: file coordinates (LPS) flipped to RAS."""
    poly = core.readSTL(path)
    pts = vtk_to_numpy(poly.GetPoints().GetData()).copy(); pts[:, :2] *= -1
    p = vtk.vtkPoints(); p.SetData(numpy_to_vtk(pts, deep=True)); poly.SetPoints(p)
    return poly

checks = []
def check(name, cond):
    checks.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name)

moduleRows, v010Rows = {}, {}
for seed in range(4):
    case = f"CASE{seed}_R"; d = os.path.join(ROOT, case); os.makedirs(d)
    C, F, P = synthetic_joint(seed)
    cpath, fpath = os.path.join(d, "condyle.stl"), os.path.join(d, "fossa.stl")
    hdr = "SPACE=LPS" if seed % 2 == 0 else ""          # odd seeds: no header, LPS assumed
    write_stl_lps(C, cpath, hdr); write_stl_lps(F, fpath, hdr)
    Cs, Fs = read_stl_as_slicer(cpath), read_stl_as_slicer(fpath)
    # landmarks in the scene (RAS), as an examiner would place them
    for session in ["E1_T1", "E1_T1"]:                  # second run must not overwrite
        mod, L, s2, s3, reg = run_module(REPO, Cs, Fs, P, LABELS, export=d,
                                         files=(cpath, fpath), caseId=case, sessionId=session)
    moduleRows[case] = (s2, reg)
    _, L1, s2_010, _, reg010 = run_module(V010, Cs, Fs, P, LABELS)
    v010Rows[case] = reg010

d0 = os.path.join(ROOT, "CASE0_R")
files = sorted(os.listdir(d0)); print(files)
check("two sessions give two CSV + two mrk.json, nothing overwritten",
      {"ATM_landmarks_CASE0_R_E1_T1.csv", "ATM_landmarks_CASE0_R_E1_T1.mrk.json",
       "ATM_landmarks_CASE0_R_E1_T1_2.csv", "ATM_landmarks_CASE0_R_E1_T1_2.mrk.json"} <= set(files))
rows = list(csv.DictReader(open(os.path.join(d0, "ATM_landmarks_CASE0_R_E1_T1.csv"))))
C0, F0, P0 = synthetic_joint(0)
ras = np.array([[float(r["R_mm"]), float(r["A_mm"]), float(r["S_mm"])] for r in rows])
lps = np.array([[float(r["LPS_X_mm"]), float(r["LPS_Y_mm"]), float(r["LPS_Z_mm"])] for r in rows])
check("CSV RAS coordinates equal the placed points exactly", np.array_equal(ras, P0))
check("CSV LPS columns are RAS with x, y negated", np.array_equal(lps, P0 * [-1, -1, 1]))
check("CSV labels in placement order", [r["Label"] for r in rows] == LABELS)
check("CSV metadata: version, case, session, file names, MD5",
      rows[0]["Version"] == "0.2.1" and rows[0]["CaseID"] == "CASE0_R" and rows[0]["ExaminerSession"] == "E1_T1"
      and rows[0]["CondyleFile"] == "condyle.stl" and rows[0]["CondyleMD5"] == core.md5OfFile(os.path.join(d0, "condyle.stl"))
      and rows[0]["FossaMD5"] == core.md5OfFile(os.path.join(d0, "fossa.stl")) and rows[0]["ModelsTransformed"] == "no")
check("CSV holds no folder path", all(os.sep not in rows[0][k] for k in ("CondyleFile", "FossaFile")))
for f in ["ATM_landmarks_CASE0_R_E1_T1.csv", "ATM_landmarks_CASE0_R_E1_T1.mrk.json"]:
    pts, space, labs = core.readLandmarks(os.path.join(d0, f))
    check(f"readLandmarks({f.split('.',1)[1]}) back to RAS equals placed points",
          np.allclose(core.convertSpace(pts, space, "RAS"), P0, atol=0, rtol=0) and labs == LABELS)
wb = openpyxl.load_workbook(os.path.join(d0, "ATM_JointSpace_Results.xlsx"))
print(wb.sheetnames)
ws = wb["Step2_Landmarks"]; hdr = [c.value for c in ws[1]]
check("Excel has Step2_Landmarks with 6 rows and RAS/LPS columns",
      ws.max_row == 7 and {"R_mm", "LPS_X_mm", "CondyleMD5"} <= set(hdr))
for pdf in ["ATM_JointSpace_Report.pdf", "ATM_JointSpace_Report_Summary.pdf"]:
    txt = "\n".join(p.extract_text() or "" for p in pdfplumber.open(os.path.join(d0, pdf)).pages)
    check(f"{pdf} lists the six landmarks", all(l in txt for l in LABELS) and "Landmarks (RAS, mm)" in txt)

# --- headless batch from the files on disk
r = subprocess.run([sys.executable, os.path.join(REPO, "batch_regions.py"), "--root", ROOT,
                    "--condyle", "condyle.stl", "--fossa", "fossa.stl", "--out", os.path.join(TMP, "regions.csv")],
                   capture_output=True, text=True)
print(r.stdout[-300:], r.stderr[-500:])
B = list(csv.DictReader(open(os.path.join(TMP, "regions.csv"))))
check("batch: one row per landmark file (4 cases x 2 sessions x csv+json = 16)", len(B) == 16)
maxdiff, maxdiff010, countsok, spaceok = 0.0, 0.0, True, True
for b in B:
    s2, reg = moduleRows[b["Case"]]
    spaceok &= b["STLSpace"] == "LPS"
    for key in ["n_posterior", "n_middle", "n_anterior", "n_excluded"]:
        countsok &= int(b[f"Step2_{key}"]) == s2[key]
    for row in reg:
        for k in ["Mean_mm", "SD_mm", "Median_mm", "Min_mm", "Max_mm", "Area_mm2", "MeanAreaWeighted_mm", "MedianAreaWeighted_mm"]:
            maxdiff = max(maxdiff, abs(float(b[f"{row['Region']}_{k}"]) - row[k]))
    for row in v010Rows[b["Case"]]:
        lab = row.get("Region") or row.get("Pole")
        for k in ["Mean_mm", "SD_mm", "Median_mm", "Min_mm", "Max_mm"]:
            maxdiff010 = max(maxdiff010, abs(float(b[f"{lab}_Discretised_{k}"]) - row[k]))
check("batch read the STL as LPS (header or default)", spaceok)
check("batch region vertex counts equal the module's (LPS files + RAS landmarks)", countsok)
print("max |batch - module v0.2.1| regional descriptor:", maxdiff)
print("max |batch discretised - module v0.1.0| regional descriptor:", maxdiff010)
check("batch continuous descriptors match the module within 1e-9 mm", maxdiff < 1e-9)
check("batch discretised descriptors reproduce v0.1.0 within 1e-9 mm", maxdiff010 < 1e-9)
print(f"\n{sum(c for _, c in checks)}/{len(checks)} checks passed")
