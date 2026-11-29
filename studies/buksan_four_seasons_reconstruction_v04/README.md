# Buksan Four Seasons Reconstruction v04

This is the 2026-11-24 experimental visual checkpoint for the eight-panel Buksan Four Seasons artwork. The nested snapshot contains the exact preserved v04 files. Start independent composition studies from this commit so they share the same vector geometry, projected fields, color roles, and land/water exclusions.

## Review the checkpoint

| Artifact | Location |
| --- | --- |
| P1–P8 composite, INK, and COLOR | [Combined](Buksan_Four_Seasons_Reconstruction_v04/review/P1_P8_v04.png) · [INK](Buksan_Four_Seasons_Reconstruction_v04/review/P1_P8_ink.png) · [COLOR](Buksan_Four_Seasons_Reconstruction_v04/review/P1_P8_color.png) |
| Previous and current compositions | [Matched v03–v04 comparison](Buksan_Four_Seasons_Reconstruction_v04/review/P1_P8_v03_v04.jpg) |
| Land/water mask | [P4–P8 mask plate](Buksan_Four_Seasons_Reconstruction_v04/review/P4_P8_LAND_OPEN_WATER_MASK.png) · [mask polygons and vector-exclusion audit](Buksan_Four_Seasons_Reconstruction_v04/audit/panel_comparison.json) |
| Full review | [Korean review HTML](Buksan_Four_Seasons_Reconstruction_v04/Datascape_Buksan_Four_Seasons_v04_REVIEW_KO.html) (download and open locally), with all eight panels and P5–P8 detail comparisons |
| P1–P8 vector data | [Season-pair JSON and individual SVG layers](Buksan_Four_Seasons_Reconstruction_v04/vectors), compressed with gzip |
| Reproduction inputs | [Generator](Buksan_Four_Seasons_Reconstruction_v04/source), [frozen parameters and fields](Buksan_Four_Seasons_Reconstruction_v04/inputs), [catalog](Buksan_Four_Seasons_Reconstruction_v04/vendor), [v03 frozen reference data](Buksan_Four_Seasons_Reconstruction_v04/reference) |

Each season pair uses a 600 × 900 mm top-down coordinate frame. Individual panel SVGs retain their pair coordinates and trim at the 300 mm seam. `inputs/open_water.json` specifies the shoreline in global P1–P8 millimeters. The audit records the computed open-water and islet polygons in the individual season-pair frames. `source/open_scene.py` applies the vector exclusions before rendering. The source tree preserves the tested build and viewer behavior, including the byte-preserved P1–P3 artifacts.

## Upstream lineage

| Upstream Draft PR | Pinned head used for provenance | Role in this checkpoint |
| --- | --- | --- |
| [#38 · Seasonal composition](https://github.com/ggooonn/Datascape/pull/38) | [`6e331beb7e405cff55feb0ea9f3982808976f907`](https://github.com/ggooonn/Datascape/commit/6e331beb7e405cff55feb0ea9f3982808976f907) | Original four-season composition lineage and the baseline recorded by the PR #40 framework. The v04 build starts from the later frozen v03 vectors and projected seasonal fields in this snapshot. |
| [#40 · Seasonal color and tone](https://github.com/ggooonn/Datascape/pull/40) | [`cd3c61ae3a19bbb50d73a8c11bf82e5547e29a74`](https://github.com/ggooonn/Datascape/commit/cd3c61ae3a19bbb50d73a8c11bf82e5547e29a74) | The upstream `framework.json` is preserved as `inputs/seasonal_tone_PR40.json`. The later v04 shoreline color transitions live in `source/open_scene.py`. |
| [#46 · Procedural vegetation and rock catalog v08](https://github.com/ggooonn/Datascape/pull/46) | [`3ca625eda63e2f22a760c9980abba3845be37fb3`](https://github.com/ggooonn/Datascape/commit/3ca625eda63e2f22a760c9980abba3845be37fb3) | The recovered catalog supplies the Python modules and presets for plant crowns, rock forms, occlusion, and ground contact. Sixty-one of the 62 vendored files match the pinned PR by Git blob hash. The archived distribution also contains `catalog/report_v08.py`, a standalone catalog-review helper outside the Buksan build. |

This branch is based on `main` at `e4934547f5b901a2fc736baf876cddc9c3af6be7`. The upstream PRs are provenance references. The rebuild uses the vendored and frozen files and requires no other branch checkout.

## Reproduce

Run from this study directory on Linux with Python 3.12. For reproducible Korean captions, install Noto CJK Sans and Serif (for example, Ubuntu's `fonts-noto-cjk` package).

```sh
python verify_manifest.py
python3.12 -m venv /tmp/buksan-v04-venv
. /tmp/buksan-v04-venv/bin/activate
cd Buksan_Four_Seasons_Reconstruction_v04
python -m pip install -r requirements.txt
PYTHONPATH=vendor python source/build.py
PYTHONPATH=vendor python source/report.py
cd ..
python verify_manifest.py
```

The two build commands update the tracked review files in the local working copy. The build checks the original v03 inputs and preserved panel exports, and audits P4–P8 for centerlines and preview widths inside the open-water area. Python 3.12.14 with the pinned NumPy, SciPy, Shapely, and Pillow dependencies reproduced all **169** archive hashes in the verification run. The tested Noto font SHA-256 values were `b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a` (Sans) and `5d9c31a059600193c9d7968a998bde886ccdc77e934006ad243b41794c496a7d` (Serif), both regular CJK TTC files. System font and image-library differences can change rendered file hashes.

## Recovery limits

- All 169 files listed in the original manifest and the manifest itself are included. The recovered archive was 82,203,204 bytes, SHA-256 `ae27d020e4e58a1f85d7f8cb553cb63e0a5d60162292c8b16d65777dc10c50b8`. No v04 generator, vector, mask, or review file was missing from that archive.
- Raw geospatial source imagery, the complete prior study packages, and the supplied historical-painting reference images were not present in the original v04 archive. They are outside the verified replay boundary. The frozen v03 vectors, projected fields, preserved Spring and P3 files, and v04 generator are all present. The historical `freeze_inputs.py` extraction command refers to older workspace packages; the reproduction commands above use the frozen inputs already included here.
- This checkpoint records a visual candidate and its vector data. Physical plotting, pigment calibration, and G-code are outside this checkpoint.
