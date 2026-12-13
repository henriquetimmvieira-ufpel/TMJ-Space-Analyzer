#!/usr/bin/env python
"""
batch_regions.py — headless stages 1–3 of the TMJ joint-space analysis from STL
meshes and saved landmark files.

For every case folder holding one condyle mesh, one fossa mesh and one or more
landmark files (one per marking session), recomputes the filtered functional
surface, the anterior / middle / posterior subdivision and the regional
descriptors, and writes one CSV row per landmark file. Each row reports, side by
side, the continuous and area-weighted descriptors (v0.2.x) and the descriptors
discretised to 0.25 mm and capped at 4.5 mm (as reported by v0.1.0), computed on
the same vertices.

Landmark files: the .mrk.json and .csv written by the module from v0.2.1 on, or
any 3D Slicer markups file (.mrk.json, .fcsv) with the six points in the module's
order. Their coordinate system is read from the file and converted to that of the
STL meshes (3D Slicer's convention: the SPACE= tag in the STL header, LPS if absent).

Requires only NumPy and VTK; the computation is shared with the 3D Slicer module
through tmj_space_core, so the numbers are those of an interactive run.

    python batch_regions.py --root /path/to/cases --list
    python batch_regions.py --root /path/to/cases --out regions.csv
"""

import argparse
import csv
import fnmatch
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tmj_space_core as core


def findCases(root, condylePattern, fossaPattern, landmarkPatterns):
    cases = []
    for dirPath, _dirNames, fileNames in os.walk(root):
        low = {f: f.lower() for f in fileNames}
        stls = [f for f in fileNames if low[f].endswith(".stl")]
        condyles = [f for f in stls if fnmatch.fnmatch(low[f], condylePattern.lower())]
        fossae = [f for f in stls if fnmatch.fnmatch(low[f], fossaPattern.lower())]
        marks = sorted(f for f in fileNames
                       if any(fnmatch.fnmatch(low[f], p.lower()) for p in landmarkPatterns))
        if len(condyles) == 1 and len(fossae) == 1 and marks:
            cases.append((os.path.relpath(dirPath, root),
                          os.path.join(dirPath, condyles[0]),
                          os.path.join(dirPath, fossae[0]),
                          [os.path.join(dirPath, m) for m in marks]))
        elif condyles or fossae or marks:
            sys.stderr.write(f"[skip] {dirPath}: {len(condyles)} condyle / {len(fossae)} "
                             f"fossa / {len(marks)} landmark file(s)\n")
    return sorted(cases)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, help="folder containing one subfolder per joint")
    ap.add_argument("--condyle", default="*condyl*.stl", help="glob for the condyle mesh")
    ap.add_argument("--fossa", default="*foss*.stl", help="glob for the articular fossa mesh")
    ap.add_argument("--landmarks", nargs="+", default=["*.mrk.json", "*landmarks*.csv", "*.fcsv"],
                    help="glob(s) for the landmark files")
    ap.add_argument("--stl-space", choices=["auto", "LPS", "RAS"], default="auto",
                    help="coordinate system of the STL files (default: header, else LPS)")
    ap.add_argument("--cutoff", type=float, default=5.0, help="functional-surface threshold (mm)")
    ap.add_argument("--out", default="regions.csv")
    ap.add_argument("--list", action="store_true", help="only list the detected cases")
    args = ap.parse_args()

    cases = findCases(args.root, args.condyle, args.fossa, args.landmarks)
    if not cases:
        sys.exit("No case folder held one condyle mesh, one fossa mesh and a landmark file.")

    if args.list:
        for name, c, f, marks in cases:
            print(f"{name}\n    condyle  : {os.path.basename(c)}\n    fossa    : {os.path.basename(f)}")
            for m in marks:
                print(f"    landmarks: {os.path.basename(m)}")
        print(f"\n{len(cases)} case(s), {sum(len(c[3]) for c in cases)} landmark file(s).")
        return

    rows = []
    for i, (name, condylePath, fossaPath, marks) in enumerate(cases, start=1):
        print(f"[{i}/{len(cases)}] {name}", flush=True)
        try:
            space = core.stlSpace(condylePath) if args.stl_space == "auto" else args.stl_space
            step1 = core.computeStep1(core.readSTL(condylePath), core.readSTL(fossaPath),
                                      cutoffMm=args.cutoff)
        except Exception as exc:                      # noqa: BLE001 - report and continue
            sys.stderr.write(f"[error] {name}: {exc}\n")
            continue
        for markPath in marks:
            try:
                pts, markSpace, labels = core.readLandmarks(markPath)
                pts = core.convertSpace(pts, markSpace, space)
                segmented, info = core.segmentRegions(step1["filtered_poly"], pts)
                stats = core.computeRegionStats(segmented)
            except Exception as exc:                  # noqa: BLE001
                sys.stderr.write(f"[error] {name} / {os.path.basename(markPath)}: {exc}\n")
                continue
            row = {"Case": name, "LandmarkFile": os.path.basename(markPath),
                   "LandmarkLabels": ";".join(labels), "STLSpace": space,
                   "CondyleMD5": core.md5OfFile(condylePath), "FossaMD5": core.md5OfFile(fossaPath),
                   "CutoffMm": args.cutoff, "Version": core.SOFTWARE_VERSION}
            row.update({f"Filtered_{k}": v for k, v in step1["filtered"].items()})
            row.update({f"Step2_{k}": v for k, v in info.items()})
            for region, s in stats.items():
                row.update({f"{region}_{k}": v for k, v in s["continuous"].items()})
                row.update({f"{region}_Discretised_{k}": v for k, v in s["discretised"].items()
                            if v is not None})
            rows.append(row)

    if not rows:
        sys.exit("No case could be processed.")

    fields = []
    for r in rows:
        fields.extend(k for k in r if k not in fields)
    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} row(s) written to {args.out}")


if __name__ == "__main__":
    main()
