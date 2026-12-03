"""Compare the serialized drawing portions of two historical/benchmark programs."""
import argparse
import hashlib
import json
from pathlib import Path


def drawing(path):
    blocks = []
    active = False
    with path.open() as stream:
        for line in stream:
            if line.startswith("; path_begin "):
                assert not active
                active = True
            if active:
                blocks.append(line)
            if line.startswith("; path_complete "):
                assert active
                active = False
    assert not active and blocks
    return blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("recovered", type=Path)
    args = parser.parse_args()
    original, recovered = drawing(args.original), drawing(args.recovered)
    assert original == recovered, "Drawing order, XYZ, or feed differs"
    print(json.dumps({"identical": True, "lines": len(original),
                      "episodes": sum(line.startswith("; path_begin ") for line in original),
                      "sha256": hashlib.sha256("".join(original).encode()).hexdigest()}, indent=2))


if __name__ == "__main__":
    main()
