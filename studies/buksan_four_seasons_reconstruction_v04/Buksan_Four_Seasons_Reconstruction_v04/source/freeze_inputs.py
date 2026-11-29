"""Extract the small working contract from preserved seasonal and catalog packages."""
import argparse
from hashlib import sha256
from pathlib import Path
import gzip
import json
import shutil

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SEASONS = ("spring", "summer", "autumn", "winter")
LIB = {
    "spring_v03": "libfile_b8582a5892d081919c0ccd293dd670ef",
    "checkpoint_v02": "libfile_3be392d197ec819194cc4afb3f0c866e",
    "catalog_v08": "libfile_2dab61bb06c08191bd93a38468302702",
}
SOURCE_KEYS = ("id", "owner_id", "group_id", "catalog_family", "catalog_form", "grammar_part", "source_root_xy_mm",
               "source_height_mm", "source_object_depth_m", "depth_m", "forward_depth", "band", "color_role",
               "width_mm", "opacity", "preview_opacity", "source_family", "occurrence_role", "composition_role")


def json_value(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
                      default=json_value).encode()


def save_gzip(path, value):
    path.write_bytes(gzip.compress(compact(value), compresslevel=5, mtime=0))


def simplify(row):
    src = row.get("source", {})
    compacted = {k: row[k] for k in ("id", "xy", "family", "role", "medium", "material", "sequence") if k in row}
    compacted["source"] = {k: src[k] for k in SOURCE_KEYS if k in src}
    compacted["intent"] = [round(v, 5) for v in row["intent"]]
    compacted["old_compression_mm"] = [round(v, 5) for v in row["compression_mm"]]
    ancestry = row.get("structural_owner") or (row.get("ancestry") or [{}])[0].get("id")
    if ancestry:
        compacted["lineage"] = ancestry
    return compacted


def find_one(base):
    return next(p for p in base.iterdir() if p.is_dir())


def freeze(work):
    c = find_one(work / "checkpoint")
    s = find_one(work / "spring")
    catalog = find_one(work / "catalog_snapshot")
    tone = work / "pr40/docs/experiments/seasonal_color_tone_v01"
    refs = {}
    def copy(f, to):
        shutil.copyfile(f, to)
        refs[str(to.relative_to(ROOT))] = {"source_name": f.name, "sha256": sha256(f.read_bytes()).hexdigest()}

    for season in SEASONS:
        source = s / "candidate/pressure_rows.json.gz" if season == "spring" else c / f"candidates/{season}/pressure_rows.REVIEW_ONLY.json.gz"
        rows = json.loads(gzip.decompress(source.read_bytes()))
        target = ROOT / f"inputs/{season}_baseline.json.gz"
        save_gzip(target, [simplify(row) for row in rows])
        refs[str(target.relative_to(ROOT))] = {
            "source_path": str(source.relative_to(s if season == "spring" else c)),
            "source_sha256": sha256(source.read_bytes()).hexdigest(), "local_sha256": sha256(target.read_bytes()).hexdigest(),
            "source_rows": len(rows), "library_id": LIB["spring_v03" if season == "spring" else "checkpoint_v02"],
            "geometry": "Original top-down mm coordinates copied without rounding. Pressure profiles retained to 5 decimals for review.",
        }
        copy(c / f"inputs/fields/{season}.npz", ROOT / f"inputs/{season}_fields.npz")
    for f, name in ((tone / "framework.json", "seasonal_tone_PR40.json"),
                    (s / "inputs/palette.spring_v13.json", "original_palette.json"),
                    (s / "candidate/schedule.json", "spring_v03_phase_reference.json")):
        copy(f, ROOT / "inputs" / name)
    vendor = ROOT / "vendor"
    vendor.mkdir(exist_ok=True)
    shutil.copytree(catalog / "catalog", vendor / "catalog", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(catalog / "config", vendor / "config", dirs_exist_ok=True)
    source_digests = {}
    for p in sorted(vendor.rglob("*")):
        if p.is_file():
            source_digests[str(p.relative_to(ROOT))] = sha256(p.read_bytes()).hexdigest()
    (ROOT / "inputs/source_provenance.json").write_text(json.dumps({"input_files":refs,"catalog_v08":LIB["catalog_v08"],
         "catalog_commit":"3ca625eda63e2f22a760c9980abba3845be37fb3","catalog_vendor_sha256":source_digests},
         ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("working_root", type=Path)
    freeze(parser.parse_args().working_root)
