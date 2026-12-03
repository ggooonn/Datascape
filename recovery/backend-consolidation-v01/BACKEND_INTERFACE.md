# Prepared vector interface

The benchmark reads the unchanged exhibition representation inside a pair directory:

| Path | Format and purpose |
|---|---|
| `inputs/pair_policy.json` | Two panel IDs in order, season, physical pigment ordering and historical approval/provenance metadata. |
| `prepared/pressure_rows.json.gz` | Gzip-compressed UTF-8 JSON array of wet episodes. A wet episode is one actual paper contact. |
| `prepared/parents.json.gz` | Gzip-compressed UTF-8 JSON array of higher-level source groups. |

Each row carries unique `id`, `parent_id`, `atomic_source_id`, `members`, `medium` (`ink` or `color`), `material`, `family`, `xy`, `intent`, `compression_mm` and `length_mm`. X/Y positions are already projected paper millimeters. Y increases down the image. Pair bounds are X 0–600 and Y 0–900. Each XY vertex has one normalized pressure intent and one nonnegative physical compression value. `intent` records artistic pressure provenance. Actual Z is `10 - compression_mm`, with separate ink and color limits. Color material is an exact configured station name such as A2 or C2. D uses MEDIUM_INK. The complete example includes historical pressure sidecars; individual-panel clipping interpolates those arrays at the clipped source segment positions.

Each parent carries `id`, `episode_ids` in coherent internal order, `medium`, `material`, `family`, `phase`, derived `episodes` and `wet_length_mm`, and `segments`. Wet segment records carry `episode_id`. An optional released continuation carries `kind: "lifted"`, `from_episode`, `to_episode` and `xy` connecting the adjacent episodes. The parent must retain the same medium and material as its rows. Source-atomic siblings must remain contiguous in execution order. The generator does not invent pressure or a station mapping.

For new vectors, use the bundled examples to match fields and units. Assign the exact physical slots, apply the established density-aware pressure preparation with appropriate calibration, and check bounds and length before the benchmark. Run the pair benchmark first, then validate panel clipping if needed. A generic centerline SVG, a display PNG or a reconstruction manifest alone does not supply calibrated per-vertex compression, atomic source ownership and slot assignments. There is no universal vector conversion included.
