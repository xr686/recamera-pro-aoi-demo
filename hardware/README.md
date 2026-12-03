# hardware — 3D-printed parts

中文说明见 [`README_zh.md`](README_zh.md)。

## `servo_disc_160mm_DS3218_v4.stl` — servo turntable disc (final, v4)

The 4-station turntable disc of the AOI demo (**BOM item 9** in
[`docs/bom.md`](../docs/bom.md)). Ø160 × 5 mm, watertight mesh, ~99.3 cm³.
PCBs rest flat on the disc top at the 4 stations; the disc bolts onto the
DS3218 servo horn.

### Print settings

| Parameter | Value |
|-----------|-------|
| Material | **PETG preferred**, PLA acceptable |
| Layer height | 0.2 mm |
| Walls | 3 perimeters |
| Infill | **100%** — thin Ø160 × 5 mm disc, stiffness matters |
| Supports | none needed |
| Orientation | sample side (top face) up |

### Assembly

- **Bottom recess Ø20.4 × 2.4 mm** seats the DS3218 **25T servo horn**;
  the center Ø9.2 mm through-hole clears the horn boss and passes the
  servo's own **M4 spline screw** — use it to lock the horn on the spline.
- Fasten the disc to the horn with **4× M3×5 screws** through the Ø3.4 mm
  holes on a 7 mm-radius cross pattern (top counterbores Ø6.5 × 1.2 mm).
  ⚠️ **Use M3×5, not M3×8** — longer screws bottom out against the servo case.
- Servo: **DS3218 270° / 20 kg·cm** version (the one used in this build).

Older dial designs (`turntable_4station`, Ø140 discs) are superseded by v4
and intentionally not included.

sha256: `0acd9dd6505d3d9ba92048eb88ee903f8d485b7ae2fe53aff98788c9eed07a79`
