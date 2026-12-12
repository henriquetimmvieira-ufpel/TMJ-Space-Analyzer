"""
tmj_space_core — geometry, statistics and landmark files shared by the TMJ Space
Analyzer 3D Slicer module and the headless batch scripts.

Depends only on NumPy and VTK, so it can be imported outside 3D Slicer.
Keeping these routines in one place guarantees that the interactive module
and the batch re-analysis produce identical numbers.
"""

import csv
import hashlib
import json
import os
import re

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

SOFTWARE_NAME = "TMJ Space Analyzer"
SOFTWARE_VERSION = "0.2.1"

DISCRETISATION_STEP_MM = 0.25      # display granularity only
DISPLAY_MAX_MM = 4.5               # upper bound of the colour scale only

# Order in which the six landmarks are placed; stage 2 reads them by position.
LANDMARK_LABELS = ["Anterior", "AM_mesial", "AM_distal", "MP_mesial", "MP_distal", "Posterior"]
REGION_LABELS = {1: "Posterior", 2: "Middle", 3: "Anterior"}
REGION_ARRAY_NAME = "AP_Manual_6pts"


def preprocessPolyData(polydata):
    """Clean, triangulate and orient normals."""
    cleaner = vtk.vtkCleanPolyData()
    cleaner.SetInputData(polydata)
    cleaner.Update()

    triangulator = vtk.vtkTriangleFilter()
    triangulator.SetInputData(cleaner.GetOutput())
    triangulator.Update()

    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(triangulator.GetOutput())
    normals.AutoOrientNormalsOn()
    normals.ConsistencyOn()
    normals.SplittingOff()
    normals.Update()

    out = vtk.vtkPolyData()
    out.DeepCopy(normals.GetOutput())
    return out


def triangleIndices(polydata):
    """(n, 3) array of triangle vertex indices, or None."""
    polys = polydata.GetPolys() if polydata is not None else None
    if polys is None or polys.GetNumberOfCells() == 0:
        return None
    if hasattr(polys, "GetConnectivityArray") and hasattr(polys, "GetOffsetsArray"):
        conn = vtk_to_numpy(polys.GetConnectivityArray())
        offs = vtk_to_numpy(polys.GetOffsetsArray())
        starts = offs[:-1][np.diff(offs) == 3]
        if starts.size:
            return np.stack([conn[starts], conn[starts + 1], conn[starts + 2]], axis=1)
        return None
    ids = vtk.vtkIdList()
    collected = []
    for cellId in range(polys.GetNumberOfCells()):
        polydata.GetCellPoints(cellId, ids)
        if ids.GetNumberOfIds() == 3:
            collected.append([ids.GetId(0), ids.GetId(1), ids.GetId(2)])
    return np.asarray(collected, dtype=np.int64) if collected else None


def vertexAreasFromPolyData(polydata):
    """Area weight of each vertex: one third of the area of its incident triangles."""
    nPts = polydata.GetNumberOfPoints() if polydata is not None else 0
    areas = np.zeros(nPts, dtype=float)
    if nPts == 0:
        return areas
    tris = triangleIndices(polydata)
    if tris is None:
        return areas
    pts = vtk_to_numpy(polydata.GetPoints().GetData()).astype(float)
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    third = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1) / 3.0
    np.add.at(areas, tris[:, 0], third)
    np.add.at(areas, tris[:, 1], third)
    np.add.at(areas, tris[:, 2], third)
    return areas


def weightedQuantile(values, weights, q):
    """Weighted quantile with linear interpolation of the weighted CDF."""
    v = np.asarray(values, dtype=float)
    w = np.asarray(weights, dtype=float)
    ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
    v, w = v[ok], w[ok]
    if v.size == 0:
        return float("nan")
    order = np.argsort(v, kind="mergesort")
    v, w = v[order], w[order]
    cw = np.cumsum(w)
    total = cw[-1]
    if total <= 0:
        return float(np.median(v))
    return float(np.interp(q, (cw - 0.5 * w) / total, v))


def summaryStats(values, weights=None):
    """Vertex-based and, when weights are given, area-weighted descriptors (mm)."""
    v = np.asarray(values, dtype=float)
    finite = np.isfinite(v)
    v = v[finite]
    keys = ["Mean_mm", "SD_mm", "Median_mm", "Min_mm", "Max_mm",
            "Area_mm2", "MeanAreaWeighted_mm", "SDAreaWeighted_mm", "MedianAreaWeighted_mm"]
    out = {"N_vertices": int(v.size)}
    if v.size == 0:
        out.update({k: None for k in keys})
        return out
    out.update({
        "Mean_mm": float(np.mean(v)),
        "SD_mm": float(np.std(v, ddof=0)),
        "Median_mm": float(np.median(v)),
        "Min_mm": float(np.min(v)),
        "Max_mm": float(np.max(v)),
    })
    if weights is None:
        out.update({k: None for k in keys[5:]})
        return out
    w = np.asarray(weights, dtype=float)
    if w.size == finite.size:
        w = w[finite]
    w = np.where(np.isfinite(w) & (w > 0), w, 0.0)
    if w.size != v.size or float(w.sum()) <= 0:
        out.update({k: None for k in keys[5:]})
        return out
    total = float(w.sum())
    wMean = float(np.sum(w * v) / total)
    out.update({
        "Area_mm2": total,
        "MeanAreaWeighted_mm": wMean,
        "SDAreaWeighted_mm": float(np.sqrt(np.sum(w * (v - wMean) ** 2) / total)),
        "MedianAreaWeighted_mm": weightedQuantile(v, w, 0.5),
    })
    return out


def discretise(values, step=DISCRETISATION_STEP_MM, displayMax=DISPLAY_MAX_MM):
    """Display-only transform: nearest multiple of `step`, clipped to the colour scale."""
    return np.clip(np.round(np.asarray(values, dtype=float) / step) * step, 0.0, displayMax)


def readSTL(path):
    reader = vtk.vtkSTLReader()
    reader.SetFileName(path)
    reader.Update()
    out = vtk.vtkPolyData()
    out.DeepCopy(reader.GetOutput())
    return out


def thresholdByPointScalar(polydata, scalarName, upperValue, lowerValue=0.0):
    thresh = vtk.vtkThreshold()
    thresh.SetInputData(polydata)
    thresh.SetInputArrayToProcess(0, 0, 0, vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS, scalarName)
    thresh.SetLowerThreshold(lowerValue)
    thresh.SetUpperThreshold(upperValue)
    thresh.SetThresholdFunction(vtk.vtkThreshold.THRESHOLD_BETWEEN)
    thresh.Update()
    geo = vtk.vtkGeometryFilter()
    geo.SetInputData(thresh.GetOutput())
    geo.Update()
    out = vtk.vtkPolyData()
    out.DeepCopy(geo.GetOutput())
    return out


def extractLargestRegion(polydata):
    conn = vtk.vtkConnectivityFilter()
    conn.SetInputData(polydata)
    conn.SetExtractionModeToLargestRegion()
    conn.Update()
    geo = vtk.vtkGeometryFilter()
    geo.SetInputData(conn.GetOutput())
    geo.Update()
    out = vtk.vtkPolyData()
    out.DeepCopy(geo.GetOutput())
    return out


def unsignedDistanceToSurface(sourcePoly, targetPoly):
    """Unsigned point-to-surface distance (mm) from every vertex of source to target."""
    f = vtk.vtkDistancePolyDataFilter()
    f.SetInputData(0, sourcePoly)
    f.SetInputData(1, targetPoly)
    f.SignedDistanceOff()
    f.ComputeSecondDistanceOff()
    f.Update()
    out = vtk.vtkPolyData()
    out.DeepCopy(f.GetOutput())
    scalars = out.GetPointData().GetScalars()
    if scalars is None:
        raise RuntimeError("Distance scalar generation failed.")
    return out, np.abs(vtk_to_numpy(scalars))


def computeStep1(condylePoly, fossaPoly, cutoffMm=5.0):
    """Stage-1 analysis: global distance map and filtered functional surface.

    Statistics are computed on the continuous distances; the discretised
    values are produced only for the colour display.
    """
    condylePoly = preprocessPolyData(condylePoly)
    fossaPoly = preprocessPolyData(fossaPoly)

    mapPoly, raw = unsignedDistanceToSurface(condylePoly, fossaPoly)

    # Same array type as the Slicer module (double), so thresholding is identical.
    rawArray = numpy_to_vtk(np.ascontiguousarray(raw, dtype=np.float64), deep=True)
    rawArray.SetName("RawAbsoluteDistance")
    mapPoly.GetPointData().AddArray(rawArray)

    globalAreas = vertexAreasFromPolyData(mapPoly)

    filteredPoly = extractLargestRegion(
        thresholdByPointScalar(mapPoly, "RawAbsoluteDistance", cutoffMm))
    filteredArr = filteredPoly.GetPointData().GetArray("RawAbsoluteDistance")
    if filteredArr is None:
        raise RuntimeError("The filtered condylar surface lost the RawAbsoluteDistance array.")
    filtered = vtk_to_numpy(filteredArr)
    filteredAreas = vertexAreasFromPolyData(filteredPoly)

    return {
        "global": summaryStats(raw, globalAreas),
        "filtered": summaryStats(filtered, filteredAreas),
        "global_discretised": summaryStats(discretise(raw)),
        "filtered_discretised": summaryStats(discretise(filtered)),
        "cutoff_mm": float(cutoffMm),
        "n_capped_vertices": int(np.sum(filtered > DISPLAY_MAX_MM)),
        "percent_capped": float(100.0 * np.sum(filtered > DISPLAY_MAX_MM) / len(filtered)) if len(filtered) else 0.0,
        "filtered_poly": filteredPoly,
    }


# ---------------------------------------------------------------------------
# Stages 2 and 3: regional subdivision from the six landmarks
# ---------------------------------------------------------------------------

def assignRegions(points, landmarks):
    """Label each vertex 1 (posterior), 2 (middle), 3 (anterior) or 0 (excluded).

    `points` (n, 3) and `landmarks` (6, 3, in LANDMARK_LABELS order) must be in the
    same coordinate frame. The arithmetic is that of stage 2 of the module since
    v0.1.0; it is invariant to the RAS/LPS flip, which negates x and y only.
    """
    points = np.asarray(points)
    p = [np.asarray(landmarks[i], dtype=float) for i in range(6)]
    p_ant, p_am_m, p_am_d, p_mp_m, p_mp_d, p_pos = p

    axis = p_ant - p_pos
    norm = np.linalg.norm(axis)
    if norm == 0:
        raise RuntimeError("Zero-length vector.")
    apAxis = axis / norm
    origin = p_pos.copy()

    proj = np.dot(points - origin, apAxis)
    cut_am = (np.dot(p_am_m - origin, apAxis) + np.dot(p_am_d - origin, apAxis)) / 2.0
    cut_mp = (np.dot(p_mp_m - origin, apAxis) + np.dot(p_mp_d - origin, apAxis)) / 2.0
    if not (cut_mp < cut_am):
        raise RuntimeError("The cuts are inconsistent: the middle–posterior boundary must "
                           "precede the anterior–middle boundary.")

    z = points[:, 2]
    am_z_level = (p_am_m[2] + p_am_d[2]) / 2.0
    mp_z_level = (p_mp_m[2] + p_mp_d[2]) / 2.0
    middle_min_z = max(am_z_level, mp_z_level)
    anterior_min_z = p_ant[2]
    posterior_min_z = p_pos[2]

    posterior = proj <= cut_mp
    middle = (~posterior) & (proj <= cut_am)
    anterior = ~(posterior | middle)
    regions = np.zeros(len(points), dtype=np.int16)
    regions[posterior & (z >= posterior_min_z)] = 1
    regions[middle & (z >= middle_min_z)] = 2
    regions[anterior & (z >= anterior_min_z)] = 3

    info = {"cut_mp": float(cut_mp), "cut_am": float(cut_am),
            "am_z_level": float(am_z_level), "mp_z_level": float(mp_z_level),
            "middle_min_z": float(middle_min_z), "anterior_min_z": float(anterior_min_z),
            "posterior_min_z": float(posterior_min_z),
            "n_posterior": int(np.sum(regions == 1)), "n_middle": int(np.sum(regions == 2)),
            "n_anterior": int(np.sum(regions == 3)), "n_excluded": int(np.sum(regions == 0))}
    return regions, info


def segmentRegions(filteredPoly, landmarks):
    """Stage 2: add the region array and keep the cells whose vertices all lie in 1–3.

    Returns (segmentedPoly, info). Same VTK pipeline as the module, so the
    vertices and areas carried into stage 3 are identical.
    """
    points = vtk_to_numpy(filteredPoly.GetPoints().GetData())
    regions, info = assignRegions(points, landmarks)
    polyOut = vtk.vtkPolyData()
    polyOut.DeepCopy(filteredPoly)
    if polyOut.GetPointData().GetArray(REGION_ARRAY_NAME) is not None:
        polyOut.GetPointData().RemoveArray(REGION_ARRAY_NAME)
    arr = numpy_to_vtk(regions, deep=True, array_type=vtk.VTK_SHORT)
    arr.SetName(REGION_ARRAY_NAME)
    polyOut.GetPointData().AddArray(arr)
    polyOut.GetPointData().SetActiveScalars(REGION_ARRAY_NAME)
    return thresholdByPointScalar(polyOut, REGION_ARRAY_NAME, 3, 1), info


def computeRegionStats(segmentedPoly):
    """Stage 3 descriptors per region: continuous (v0.2.x), area-weighted (v0.2.x)
    and discretised to 0.25 mm and capped at 4.5 mm (as reported by v0.1.0)."""
    pd = segmentedPoly.GetPointData()
    seg = pd.GetArray(REGION_ARRAY_NAME)
    dist = pd.GetArray("RawAbsoluteDistance")
    if seg is None or dist is None:
        raise RuntimeError("Segmented surface lacks the region or distance array.")
    segments = vtk_to_numpy(seg)
    distances = vtk_to_numpy(dist)
    areas = vertexAreasFromPolyData(segmentedPoly)
    ok = np.isfinite(distances)
    segments, distances, areas = segments[ok], distances[ok], areas[ok]
    out = {}
    for segId, label in REGION_LABELS.items():
        mask = segments == segId
        out[label] = {"continuous": summaryStats(distances[mask], areas[mask]),
                      "discretised": summaryStats(discretise(distances[mask]))}
    return out


# ---------------------------------------------------------------------------
# Landmark files
# ---------------------------------------------------------------------------

def convertSpace(points, fromSpace, toSpace):
    """RAS <-> LPS: negate the first two coordinates."""
    pts = np.array(points, dtype=float, copy=True)
    fromSpace, toSpace = fromSpace.upper(), toSpace.upper()
    if fromSpace not in ("RAS", "LPS") or toSpace not in ("RAS", "LPS"):
        raise ValueError("Coordinate system must be RAS or LPS.")
    if fromSpace != toSpace:
        pts[..., 0] *= -1.0
        pts[..., 1] *= -1.0
    return pts


def md5OfFile(path, chunk=1 << 20):
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.md5()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


LANDMARK_CSV_FIELDS = [
    "Index", "Label", "R_mm", "A_mm", "S_mm", "LPS_X_mm", "LPS_Y_mm", "LPS_Z_mm",
    "Software", "Version", "ExportedAt", "CaseID", "ExaminerSession",
    "CondyleFile", "CondyleMD5", "FossaFile", "FossaMD5", "ModelsTransformed",
]


def landmarkRows(pointsRAS, labels=None, metadata=None):
    """One row per landmark, with RAS and LPS coordinates and repeated metadata."""
    pts = np.asarray(pointsRAS, dtype=float)
    lps = convertSpace(pts, "RAS", "LPS")
    labels = list(labels) if labels else LANDMARK_LABELS[:len(pts)]
    meta = {"Software": SOFTWARE_NAME, "Version": SOFTWARE_VERSION}
    meta.update(metadata or {})
    rows = []
    for i, (p, q) in enumerate(zip(pts, lps), start=1):
        row = {k: meta.get(k, "") for k in LANDMARK_CSV_FIELDS}
        row.update({"Index": i, "Label": labels[i - 1] if i - 1 < len(labels) else "",
                    "R_mm": float(p[0]), "A_mm": float(p[1]), "S_mm": float(p[2]),
                    "LPS_X_mm": float(q[0]), "LPS_Y_mm": float(q[1]), "LPS_Z_mm": float(q[2])})
        rows.append(row)
    return rows


def writeLandmarksCSV(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LANDMARK_CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (repr(v) if isinstance(v, float) else v) for k, v in row.items()})


def landmarkFileStem(folder, name):
    """Path stem in `folder` such that neither <stem>.mrk.json nor <stem>.csv exists,
    so that landmark files are never overwritten (suffix _2, _3, ... if needed)."""
    stem = os.path.join(folder, name)
    k = 1
    candidate = stem
    while os.path.exists(candidate + ".mrk.json") or os.path.exists(candidate + ".csv"):
        k += 1
        candidate = f"{stem}_{k}"
    return candidate


def safeFileToken(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(text)).strip("_.")


def _orderByLabel(points, labels):
    """Reorder to LANDMARK_LABELS when the file carries exactly those labels."""
    if len(labels) >= 6 and set(LANDMARK_LABELS) <= set(labels[:6]) and len(set(labels[:6])) == 6:
        idx = [labels.index(l) for l in LANDMARK_LABELS]
        return points[idx], [labels[i] for i in idx]
    return points[:6], labels[:6]


def readLandmarks(path):
    """Read six landmarks from a Slicer .mrk.json, a .fcsv or this module's CSV.

    Returns (points (6, 3), space 'RAS' or 'LPS', labels).
    """
    low = path.lower()
    if low.endswith(".json"):
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
        markup = doc["markups"][0]
        space = str(markup.get("coordinateSystem", "LPS")).upper()
        cps = [c for c in markup.get("controlPoints", [])
               if c.get("positionStatus", "defined") == "defined"]
        pts = np.array([c["position"] for c in cps], dtype=float)
        labels = [c.get("label", "") for c in cps]
    elif low.endswith(".fcsv"):
        space, pts, labels = "LPS", [], []
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("#"):
                    m = re.search(r"CoordinateSystem\s*=\s*(\S+)", line)
                    if m:
                        v = m.group(1).upper()
                        space = "RAS" if v in ("RAS", "0") else "LPS"
                    continue
                parts = next(csv.reader([line]))
                if len(parts) >= 12:
                    pts.append([float(parts[1]), float(parts[2]), float(parts[3])])
                    labels.append(parts[11])
        pts = np.array(pts, dtype=float)
    elif low.endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        rows.sort(key=lambda r: int(r.get("Index") or 0))
        space = "RAS"
        pts = np.array([[float(r["R_mm"]), float(r["A_mm"]), float(r["S_mm"])] for r in rows])
        labels = [r.get("Label", "") for r in rows]
    else:
        raise ValueError(f"Unsupported landmark file: {path}")
    if len(pts) < 6:
        raise RuntimeError(f"{os.path.basename(path)}: {len(pts)} landmark(s), 6 required.")
    pts, labels = _orderByLabel(pts, labels)
    return pts, space, labels


def stlSpace(path, default="LPS"):
    """Coordinate system declared in an STL header (as 3D Slicer writes it), else `default`."""
    with open(path, "rb") as handle:
        head = handle.read(256)
    m = re.search(rb"SPACE=(RAS|LPS)", head, re.IGNORECASE)
    return m.group(1).decode().upper() if m else default.upper()
