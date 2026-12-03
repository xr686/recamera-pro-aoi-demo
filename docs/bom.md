# Bill of Materials

| # | Item | Spec | Qty | Notes |
|---|------|------|-----|-------|
| 1 | reCamera Pro | RV1126B, reCamera OS | 1 | vision + app runtime ([Seeed Studio](https://www.seeedstudio.com/)) |
| 2 | reCamera Pro base board | with J7 10-pin MX1.25 header | 1 | provides UART4 + power |
| 3 | Seeed XIAO ESP32-C5 | MicroPython-capable dev board | 1 | turntable controller |
| 4 | DS3218 digital servo | 20 kg·cm, **270° version**, 50 Hz PWM | 1 | rotates the turntable disc |
| 5 | WS2812B LED ring | 16 pixels, 5 V | 1 | PASS/FAIL verdict indicator |
| 6 | Power supply | 5 V / 4 A DC adapter | 1 | servo + LED ring (not USB!) |
| 7 | MX1.25 cable | 10-pin or individual pigtails | 1 | J7 breakout |
| 8 | Dupont wires | F/M as needed | ~6 | XIAO ↔ J7 / servo / LED |
| 9 | Servo turntable disc (3D-printed) | Ø160 × 5 mm, PETG (PLA OK) | 1 | STL: [`hardware/servo_disc_160mm_DS3218_v4.stl`](../hardware/servo_disc_160mm_DS3218_v4.stl) — print 0.2 mm layers, 3 walls, **100% infill**, no supports; mounts on the DS3218 25T horn with 4× **M3×5** screws (see [`hardware/README.md`](../hardware/README.md)) |
| 10 | PCB test samples | 4 boards (known component counts) | 4 | for calibration + rules |
| 11 | 2020 aluminum extrusion | 15 cm | 2 | frame uprights |
| 12 | 2020 aluminum extrusion | 30 cm | 1 | frame base beam |
| 13 | 2020 extrusion handle | 9 cm | 1 | carry handle |
| 14 | DC power jack | panel-mount, matches the PSU plug | 1 | 5 V input connector |
| 15 | 1/4"-20 to M5 screw adapter | camera thread adapter | 1 | camera mounting |

## Optional

- USB-C cable for flashing the XIAO (data-capable).
- Small screwdriver kit for the MX1.25 connector.
- 3D printer for the turntable disc — the final STL is included under [`hardware/`](../hardware/) (PETG preferred, PLA acceptable; 100% infill for the thin Ø160 × 5 mm disc). Older dial designs are superseded.

## Firmware / software (downloadable, versions pinned in this repo)

| Item | Version | Location |
|------|---------|----------|
| MicroPython for XIAO ESP32-C5 | v1.29.0 | `xiao-firmware/SEEED_XIAO_ESP32C5-v1.29.0.bin` (also on [micropython.org](https://micropython.org/download/SEEED_XIAO_ESP32C5/)) |
| AOI detection model (components34.rknn) | YOLOv8n, 34 classes, FP16 | bundled inside `camera-app/aoi-pcb-detect.tar.gz` |
| Source dataset/model | [lukemitter7/Component-Detection](https://huggingface.co/datasets/lukemitter7/Component-Detection) v.5 | see `model-conversion/` |
