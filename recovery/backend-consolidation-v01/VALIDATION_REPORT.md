# Validation report

Python 3.12.16. Exact runtime requirements are in `requirements.txt`.

| Verification | Result |
|---|---|
| PR #32 production tests at eda6069 | 215 passed, 2 skipped. The tests run against the committed October source. |
| November 9 guard | Same approved numeric command hashes before and after. Modified wash configuration rejected before motion in all three tested entry paths. |
| Historical v04 washing replay | 12 serialized command sidecars evaluated; drawing/pressure events unchanged; parked waits retained. Modeled improvement across jobs was 76.09–442.27 s. |
| Full Spring P1–P2 output | 2,931 wet episodes; 221 loads; 25 cleaning sequences; 27 water visits; 25 purge contacts. Bounds, pressure, return position, stage waits, reload budgets and numerical readback passed. |
| Exact v04 drawing comparison | All 2,931 serialized path blocks, including 244,202 lines of markers and numerical movement, matched the historical WET output exactly. |
| Full pair runtime | 156.984 min modeled, compared with 160.722 min historically modeled. Change is 3.738 min. Neither is an observed wall-clock time. |
| Compact benchmark | 4 wet episodes, 4 loads, 4 cleaning sequences, 6 water visits and 4 purges. |
| Latest Spring four-phase experiments | Archived candidates and source/audit evidence recovered. The common recovery benchmark uses the three original material stages; it does not claim to execute or physically qualify the experimental schedules. |

Machine qualification of a newly emitted file is outstanding. See `validation/results/` for the numerical and historical outputs. The separately saved full pair fixture is an offline benchmark.
