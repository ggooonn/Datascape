# Machine and material configuration

Use `config/config.X860.Y900.UNCHANGED.yaml` as the preserved controller snapshot. The archived YAML reports the board driver label MKS DLC32 V2.1. Earlier user records name the physical board as DLC32 V2.2 and describe Y898 registration. This recovery job uses the v04/v02 numerical profile. Verify installed controller identity, actual travel and current G54 independently before qualifying output.

| Setting | Recovered value |
|---|---|
| Mode and coordinate transform | G21/G90/G94/G54. X unchanged and machine Y = 900 − artwork Y. Registered start X0/Y900/Z35, park X800/Y800/Z35. |
| Numeric workspace | X 0–860, Y 0–900, Z −11 to 35 mm. Pair paper X 0–600. Shared seam X300. |
| Z references | Station transfer Z35, paper hover Z20, approach/released continuation Z15, nominal paper touch Z10. Ink compression ≤6 mm, color ≤4 mm. |
| Feed | Draw F6000, paper approach F7000, pressure/contact/release F2000. Wet travel F12000, ordinary/depleted transfer up to F15000, segmented arrival typically F3000. Station-specific motion is encoded in the profile. |
| Timing model | XYZ acceleration 1500/1500/1000 mm/s², axis rates 20000/20000/8000 mm/min, junction deviation 0.01 mm. |
| Ink | Two wells, LIGHT and MEDIUM. Shallow nominal immersion 0.5 mm, dwell 0.5 s. Reload at 1200 mm or 20 paper contacts. |
| Color | Physical A1–D5 grid in `inputs/R03h_ink.json` and `inputs/R03h_color.json`. Shallow nominal immersion 1 mm, dwell 1 s. Reload at 600 mm or 15 paper contacts. |
| Washing | X825–855/Y45 at Z18/F1200, 10 s of modeled active motion. Approach traverses Z20. No stopped dwell contributes to the active seconds. |
| Purge | X840/Y137.5/Z4.5, approach Z6.5, 3 s and one contact per cleaning sequence. |
| End of job | Three 10 s water visits, then one purge, then park and M2. |
| Drying | Parked 300 s after LIGHT, 180 s after MEDIUM. Numerical dwell does not establish physical dryness. |

The actual loading XYZ includes the well's dip and lip geometry. The two nominal ink station center XY values are (840, 252.5) and (840, 402.5). Color centers are X824.5 in A/C and X847 in B/D. A/B Y values start at 521.5, C/D at 721.5, with 33 mm spacing. Backend validation checks nominal hardware geometries; liquid levels and container clearance depend on installation.

Backend v04 used Z20, about F240, 15 seconds and two absorbent contacts. The approved replacement uses the settings above. `SKY_TARGET → A3` remains a historical unapproved Autumn/Winter proposal. No new slot, dilution or mounting offsets were created during recovery.
