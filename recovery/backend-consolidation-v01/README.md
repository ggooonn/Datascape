# Datascape Backend — Recovered Baseline v01

This checkpoint combines the November 8–9 common execution source and the original November 9 two-file patch. The preserved v04 Spring P1–P2 prepared paths are the reference vector input. The three material stages of this baseline are LIGHT INK, MEDIUM INK and COLOR. The later experimental Spring four-phase ink scheduler remains in the recovery archive.

## Run the offline benchmark

From this directory, using Python 3.12:

```sh
python -m venv .venv
# Activate the virtual environment for your platform.
python -m pip install -r requirements.txt
python validation/generate_benchmark.py --out output/subset
```

The command generates a numerical G-code fixture and an accompanying readback report. The small example contains four complete, unaltered Spring episodes. The full transfer ZIP includes the complete preserved Spring pair:

```sh
python validation/generate_benchmark.py --pair examples/spring_pair --out output/spring-pair
python validation/generate_benchmark.py --pair examples/spring_pair --panel 0 --out output/p1
```

This entry point calls the original integrated command builder, serializer and numerical readback. It uses a temporary working copy and writes the fixture only after successful checks. The original review checkpoint's production export gate remains in the original source. The fixture is offline output with no machine qualification. Use a new output directory for each comparison.

See [architecture](BACKEND_ARCHITECTURE.md), [input interface](BACKEND_INTERFACE.md), [machine configuration](MACHINE_CONFIGURATION.md), [validation](VALIDATION_REPORT.md), and [AI handoff](AI_HANDOFF.md). The controller YAML is a historical reference snapshot.
