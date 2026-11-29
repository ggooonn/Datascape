"""Verify the preserved v04 snapshot against its original SHA-256 manifest."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "Buksan_Four_Seasons_Reconstruction_v04"


def main():
    manifest = json.loads((ROOT / "MANIFEST_SHA256.json").read_text(encoding="utf-8"))
    mismatches = []
    for name, expected in manifest.items():
        path = ROOT / name
        if not path.is_file():
            mismatches.append(f"{name} (missing)")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            mismatches.append(f"{name} (hash mismatch)")
    if mismatches:
        raise SystemExit("\n".join(mismatches))
    print(f"Verified {len(manifest)} original v04 files.")


if __name__ == "__main__":
    main()
