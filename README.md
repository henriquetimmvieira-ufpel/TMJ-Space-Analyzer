# TMJ Space Analyzer

An open-source, research-oriented **scripted module for 3D Slicer** to explore three-dimensional distances between the mandibular condyle and the articular fossa using segmented surface meshes from cone-beam computed tomography (CBCT).

> **Archived research implementation:** The original version used in the study is available as [v0.1.0](https://github.com/henriquetimmvieira-ufpel/TMJ-Space-Analyzer/releases/tag/v0.1.0) and archived on [Zenodo](https://doi.org/10.5281/zenodo.24286265). Version v0.2.0 is archived under DOI [10.5281/zenodo.24290837](https://doi.org/10.5281/zenodo.24290837). The current version is v0.2.1, archived under DOI [10.5281/zenodo.25156081](https://doi.org/10.5281/zenodo.25156081), which computes exactly what v0.2.0 computes and additionally saves the landmark coordinates.

## Current features

- Imports condylar and articular-fossa models already loaded in the 3D Slicer scene.
- Computes unsigned point-to-surface distances with VTK (`vtkDistancePolyDataFilter`).
- Filters the condylar surface by a configurable distance cutoff (default: 5 mm).
- Divides the filtered surface into anterior, middle and posterior regions using **six manually placed landmarks**.
- Exports distance summaries, regional comparisons, screenshots, Excel workbooks and PDF reports.
- Saves the six landmark coordinates automatically at Step 2 (from v0.2.1), as a 3D Slicer markups file and as CSV, and reloads them for re-analysis.
- Recomputes the whole analysis without the graphical interface from the STL meshes and the saved landmark files (`batch_regions.py`).
- Displays exploratory comparisons against adjustable values derived from **linear** joint-space measurements.

**Important:** This is a methodological research tool. The reference-value comparisons are experimental and **are not validated diagnostic thresholds**. It is not intended to guide clinical treatment decisions.

## Requirements

- [3D Slicer](https://www.slicer.org/) with its embedded Python, NumPy and VTK.
- Optional Python packages: `openpyxl` (Excel export) and `reportlab` (PDF export).
- Two surface model nodes: mandibular condyle and articular fossa, segmented and prepared before analysis.

## Installation

1. Download `ATMJointSpaceAnalyzer.py` and `tmj_space_core.py` and keep both in the same folder.
2. In 3D Slicer, open **Edit → Application Settings → Modules** and add the folder containing the file to **Additional module paths**; restart Slicer if required.
3. Open **TMJ Space Analyzer** in the module selector.
4. If Excel or PDF export is unavailable, install the optional dependencies in Slicer's Python environment, for example from its Python console: `slicer.util.pip_install("openpyxl reportlab")`.

These steps describe manual loading of the scripted module; publishing through the official 3D Slicer Extensions Index has not been established.

## Current workflow

1. Load and select the **mandibular condyle** and **articular fossa** as model nodes. Choose the filtering cutoff and an export folder, then run **Step 1**.
2. Fill in **Case ID** and **Examiner / session** (for example `CASE7_R` and `E1_T1`). Select **Create standard 6-point list** and place the landmarks in the exact order shown in the module: anterior limit, two anterior–middle boundary points, two middle–posterior boundary points, and posterior limit. Run **Step 2**; the landmarks are saved to the export folder at this point. To repeat an analysis from saved landmarks, use **Load landmark file...** instead of placing new points.
3. Run **Step 3** to generate the regional summaries, experimental reference comparisons and reports.

For scientific replication, record acquisition parameters, segmentation protocol, mesh-preprocessing operations, software revision and filtering threshold. From v0.2.1 the module records the landmark positions itself (see below).

## Landmark files (v0.2.1)

Each run of Step 2 with an export folder set writes, next to the Excel workbook and the PDF reports:

- `ATM_landmarks_<case>_<session>.mrk.json` — the landmark list as a 3D Slicer markups file (LPS coordinates, Slicer's file convention), which can be dragged back into Slicer;
- `ATM_landmarks_<case>_<session>.csv` — one row per landmark, in placement order, with RAS coordinates (as shown in the Slicer scene) and LPS coordinates (as in Slicer's model and markups files), the software version, the export time, the case and session identifiers, the file names and MD5 checksums of the condyle and fossa meshes, and whether any model carried a transform.

The same table is written to the `Step2_Landmarks` worksheet and printed in both PDF reports. Existing landmark files are never overwritten: a repeated session receives the suffix `_2`, `_3`, and so on. Only file names, never folder paths, are recorded. If no export folder is set, Step 2 warns that the landmarks were not saved.

Step 2 refuses a landmark list whose standard labels are out of placement order, because the regions are built from the points by position.

The checksums identify the meshes on which the landmarks were placed; landmarks are meaningful only on those meshes, in the coordinate frame in which they were loaded. Avoid applying transforms to the models before placing landmarks.

## Research implementation notes

Version v0.1.0 preserves the original implementation: continuous distances are calculated and stored internally, while numerical summaries use vertex-based distances rounded to 0.25 mm (capped at 4.5 mm). Area-weighted statistics are not implemented in this version. The software-generated vertex-level confidence intervals should not be interpreted as patient-level inferential intervals.

The anterior, middle and posterior regions are defined using six manually placed anatomical landmarks, including user-defined anterior–middle and middle–posterior boundaries. Comparison with published linear reference values is exploratory and not clinically validated.

Version v0.2.0 computes all numerical summaries from the continuous point-to-surface
distances. The 0.25 mm discretisation and the 4.5 mm upper bound are applied only to the
colour display, so the reported maximum of the distance map is the true maximum.
Area-weighted descriptors are reported alongside the vertex-based ones, each vertex being
weighted by one third of the area of its incident triangles. The vertex-level confidence
intervals were removed, because neighbouring vertices are spatially autocorrelated and do
not constitute independent observations. The anterior, middle and posterior subdivisions
are referred to as regions rather than poles throughout the interface, reports and
spreadsheets. Values produced by v0.2.0 therefore differ from those produced by v0.1.0,
and the two versions should not be mixed within a single analysis.

## Batch re-analysis

`batch_step1.py` reproduces the stage-1 analysis for a folder of cases without the
graphical interface, requiring only the two STL meshes of each joint; landmark files are
not needed, because the regional subdivision belongs to stages 2 and 3. It writes one CSV
row per joint with the continuous, area-weighted and discretised statistics side by side.

    python batch_step1.py --root <folder> --list
    python batch_step1.py --root <folder> --out step1_continuous.csv

`batch_regions.py` reproduces stages 1 to 3 from the two STL meshes and one or more landmark
files per joint (for example, one per examiner and session), writing one CSV row per landmark
file. Each row reports the regional descriptors computed from continuous distances, vertex-based
and area-weighted (v0.2.x), and, on the same vertices, the descriptors discretised to 0.25 mm and
capped at 4.5 mm that v0.1.0 reported. The coordinate system of each landmark file is read from
the file and converted to that of the meshes, taken from the `SPACE=` tag of the STL header as
3D Slicer does (LPS if absent; override with `--stl-space`).

    python batch_regions.py --root <folder> --list
    python batch_regions.py --root <folder> --condyle "A.stl" --fossa "B.stl" --out regions.csv

The computation is shared with the Slicer module through `tmj_space_core.py`, so batch and
interactive runs return identical values.

## Tests

`tests/` runs the module's computations outside 3D Slicer, with only the display stubbed, on
synthetic joints. `test_equivalence.py` checks that v0.2.1 returns exactly the values of
v0.2.0 (it reads v0.2.0 from the git tag); `test_export_roundtrip.py` checks the landmark
files, their reloading and `batch_regions.py`, including the reproduction of the v0.1.0
discretised descriptors. They need VTK, NumPy and git; the second also openpyxl, reportlab
and pdfplumber.

    python tests/test_equivalence.py
    python tests/test_export_roundtrip.py
    python tests/test_misc.py

## Data and privacy

No identifiable CBCT scans or patient-derived meshes should be committed to this software repository. Any anonymised research meshes, landmarks and analysis datasets should be reviewed under the relevant ethics approval before deposit in a separate, versioned research-data archive.

## Citation and licence

See [CITATION.cff](CITATION.cff) for software citation metadata. The source is licensed under the [Apache License, Version 2.0](LICENSE). Cite the version actually used. The implementation used in the original study is v0.1.0,
archived under DOI [10.5281/zenodo.24286265](https://doi.org/10.5281/zenodo.24286265).
Version v0.2.0 is archived under DOI [10.5281/zenodo.24290837](https://doi.org/10.5281/zenodo.24290837),
version v0.2.1 under DOI [10.5281/zenodo.25156081](https://doi.org/10.5281/zenodo.25156081), and the concept DOI [10.5281/zenodo.24286264](https://doi.org/10.5281/zenodo.24286264) always resolves to the latest version.

## Project contact

Henrique Timm Vieira — Federal University of Pelotas (UFPel), Brazil.
