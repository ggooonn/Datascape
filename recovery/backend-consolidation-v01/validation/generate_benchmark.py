"""Run recovered execution code offline against a prepared pair or panel."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

PACKAGE = Path(__file__).resolve().parents[1]


def verify_inputs(parents, rows, profile):
    ids = [episode for parent in parents for episode in parent["episode_ids"]]
    if len(ids) != len(set(ids)) or set(ids) != set(rows):
        raise ValueError("Parent-to-episode membership must be complete and unique.")
    stages = set()
    for parent in parents:
        for episode in parent["episode_ids"]:
            row = rows[episode]
            xy, intent, compression = row["xy"], row["intent"], row["compression_mm"]
            cap = {"ink": 6, "color": 4}[row["medium"]]
            if (row["parent_id"], row["medium"], row["material"]) != (
                parent["id"], parent["medium"], parent["material"]
            ):
                raise ValueError(f"Parent metadata mismatch for {episode}")
            expected_ink_stage = "MEDIUM_INK" if row["family"] == "D" else None
            if row["medium"] == "ink":
                allowed = {expected_ink_stage} if expected_ink_stage else {"LIGHT_INK", "MEDIUM_INK"}
            else:
                allowed = {name for name, station in profile.data["stations"].items()
                           if station["kind"] == "palette"}
            if row["material"] not in allowed:
                raise ValueError(f"Unknown or inappropriate material for {episode}")
            if not (len(xy) >= 2 and len(xy) == len(intent) == len(compression)):
                raise ValueError(f"Vertex/pressure array mismatch for {episode}")
            if not all(0 <= x <= 600 and 0 <= y <= 900 for x, y in xy):
                raise ValueError(f"Artwork bounds exceeded for {episode}")
            if not all(0 <= a <= 1 for a in intent) or not all(0 <= z <= cap for z in compression):
                raise ValueError(f"Pressure bounds exceeded for {episode}")
            actual_length = sum(math.dist(a, b) for a, b in zip(xy, xy[1:]))
            if not math.isclose(actual_length, row["length_mm"], rel_tol=1e-8, abs_tol=1e-6):
                raise ValueError(f"Length mismatch for {episode}")
            stages.add(row["material"] if row["medium"] == "ink" else "COLOR")
    if stages != {"LIGHT_INK", "MEDIUM_INK", "COLOR"}:
        raise ValueError("The integrated benchmark requires both inks and color.")


def validate_commands(commands, rows, material, profile, settings, verify_active, purge_count):
    events = material["events"]
    episode_order = [c.fragment_id for c in commands if c.action == "path_begin"]
    assert episode_order == [e["episode_id"] for e in events] == material["expected_episode_order"]
    assert len(episode_order) == len(rows) == len(set(episode_order))
    for command in commands:
        if command.artistic_pressure is None:
            continue
        row = rows[command.fragment_id]
        vertex = command.source_vertex
        x, y = row["xy"][vertex]
        expected = (x, 900 - y, 10 - row["compression_mm"][vertex])
        assert all(abs(a - b) <= 5.1e-10 for a, b in zip(command.xyz, expected))
        assert command.artistic_pressure == row["intent"][vertex]
    assert all(not load["wash_performed"] for load in material["loads"]
               if load["previous_material"] == load["slot"])
    assert not any(e["distance_overrun_mm"] > 1e-7 or e["contact_overrun"] for e in events)
    limits = [(settings["ink_distance_limit_mm"], settings["ink_contact_limit"]),
              (settings["color_distance_limit_mm"], settings["color_contact_limit"])]
    for load in material["loads"]:
        assert load["both_counters_reset"]
        expected = 0.5 if load["stage"] != "COLOR" else 1
        assert load["immersion_mm"] == load["dwell_seconds"] == expected
    waits = [c.seconds for c in commands if c.action.startswith("drying_wait_") and c.kind == "dwell"]
    assert waits == [300, 180]
    blocks = {"interstage": 0, "pigment_change": 0, "terminal": 0}
    start = None
    for index, command in enumerate(commands):
        for name in blocks:
            if command.action == name + "_cleanup_begin":
                assert start is None
                start = index
            if command.action == name + "_cleanup_complete":
                assert start is not None
                block = commands[start:index + 1]
                assert purge_count(block) == 1
                assert sum(c.action == "active_washing_begin" for c in block) == (3 if name == "terminal" else 1)
                start = None
                blocks[name] += 1
    assert start is None
    expected_color_washes = sum(
        load["wash_source"] == "actual_material_change_full_10s_one_purge"
        for load in material["loads"]
    )
    assert blocks == {"interstage": 2, "pigment_change": expected_color_washes, "terminal": 1}
    wash_seconds, runtime = verify_active(commands, profile)
    assert len(wash_seconds) == sum(blocks.values()) + 2
    return {
        "contacts": len(events), "loads": len(material["loads"]),
        "stages": [s["stage"] for s in material["stages"]],
        "reload_limits_mm_and_contacts": limits, "parked_drying_seconds": waits,
        "wash_sequences": blocks, "water_visits": len(wash_seconds),
        "purge_contacts": purge_count(commands),
        "active_wash_seconds_range": [min(wash_seconds), max(wash_seconds)],
        "modeled_runtime_seconds": runtime, "physical_validation": False,
    }


def run(pair, output, panel):
    sys.path.insert(0, str(PACKAGE / "source"))
    with TemporaryDirectory(prefix="datascape-benchmark-") as directory:
        temporary = Path(directory)
        for name in ("inputs", "prepared"):
            shutil.copytree(pair / name, temporary / name)
        os.environ["DATASCAPE_PAIR_ROOT"] = str(temporary)
        from artwork import select
        from checkpoint_cleaning import require_frozen_approval
        from engine import decode, profile, _serialize
        from exhibition_generate import build
        from utils import digest, read
        from verify_approved_washing import verify_active, purge_count

        require_frozen_approval()
        settings = read(PACKAGE / "inputs/execution_settings.json")
        machine = profile()
        parents, rows = select(panel)
        verify_inputs(parents, rows, machine)
        commands, material = build(parents, rows, "INTEGRATED", machine, settings)
        header = "; OFFLINE RECOVERY BENCHMARK ONLY. NO MACHINE QUALIFICATION.\n"
        gcode = header + _serialize(commands, machine, digest(settings), "RECOVERY_BENCHMARK", "NUMERIC_CHECK")
        decoded = decode(gcode, commands, machine)
        result = validate_commands(decoded, rows, material, machine, settings, verify_active, purge_count)
        result["gcode_sha256"] = hashlib.sha256(gcode.encode()).hexdigest()
        result["station_transfer_bounds_and_pressure_readback_passed"] = True
        result["inputs_sha256"] = {
            name: hashlib.sha256((pair / name).read_bytes()).hexdigest()
            for name in ("inputs/pair_policy.json", "prepared/pressure_rows.json.gz", "prepared/parents.json.gz")
        }
        output.mkdir(parents=True, exist_ok=True)
        (output / "RECOVERY_BENCHMARK.gcode").write_bytes(gcode.encode())
        (output / "BENCHMARK_READBACK.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", type=Path, default=PACKAGE / "examples" / "spring_subset")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panel", type=int, choices=(0, 1))
    args = parser.parse_args()
    if not __debug__:
        parser.error("Numeric checks require Python assertions. Remove -O.")
    run(args.pair.resolve(), args.out.resolve(), args.panel)


if __name__ == "__main__":
    main()
