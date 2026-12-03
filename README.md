<div align="center">

# 🔍 reCamera Pro AOI Demo — 4-Station PCB Component Inspection

**An end-to-end Automated Optical Inspection demo on Seeed reCamera Pro (RV1126B) + XIAO ESP32-C5**

![Platform](https://img.shields.io/badge/Platform-reCamera%20Pro%20%7C%20RV1126B-2ea44f)
![Model](https://img.shields.io/badge/Model-YOLOv8n%20%7C%2034--class%20%7C%20RKNN-blue)
![MCU](https://img.shields.io/badge/MCU-XIAO%20ESP32--C5%20%7C%20MicroPython-blueviolet)
![Turntable](https://img.shields.io/badge/Turntable-4%20Stations-teal)
![Status](https://img.shields.io/badge/Status-Demo%20Only%20%C2%B7%20Not%20Production%20AOI-orange)

[简体中文](./README_zh.md) | English

</div>

---

<div align="center">
<img src="https://files.seeedstudio.com/wiki/reCamera-Pro/Application/AOI/AOI_1.jpg" width="720" alt="reCamera Pro AOI demo rig" />
<br/>
<em>The 4-station AOI demo rig: reCamera Pro looking down at a servo-driven turntable, with a XIAO ESP32-C5 driving the servo and the WS2812B verdict ring.</em>
</div>

<div align="center">
<img src="https://files.seeedstudio.com/wiki/reCamera-Pro/Application/AOI/AOI_14.gif" width="720" alt="AOI demo loop in motion" />
<br/>
<em>Demo loop in motion: rotate → detect → golden-template match → PASS (green) / FAIL (red blink) verdict.</em>
</div>

> ## ⚠️ Demo limitations — please read first
>
> **reCamera Pro is fully capable of real AOI inspection.** To get production-quality results, fine-tune the bundled detector on images of your own PCBs — or train a dedicated PCB model — and pair it with controlled lighting and fixtures. This demo deliberately ships an **untuned general-purpose model**, so the results you see here show the out-of-the-box workflow, **not the inspection accuracy the hardware can ultimately deliver**.
>
> **This project demonstrates an end-to-end AOI-style workflow; it is NOT a rigorous AOI inspection method and NOT production-ready.**
>
> - The detector is a **general-purpose electronic-component model** (YOLOv8n, 34 classes) that has **not been fine-tuned** for these specific PCBs or this inspection task.
> - As a result, **missing/ghost boxes sometimes do not line up with the actual component positions**, and **mis-detections happen**: an intact board can be reported as **FAIL** (false alarm), and a genuinely removed component can be **missed** (false negative).
> - Results are sensitive to **lighting conditions, board placement on the turntable, and the golden reference sample**.
> - A production-grade AOI system requires a **task-specific trained model**, **controlled lighting and mechanical fixtures**, and **validated inspection rules** — none of which this demo claims to provide.

An end-to-end **Automated Optical Inspection (AOI)** demo built on the
[Seeed reCamera Pro](https://www.seeedstudio.com/) (RV1126B): a servo-driven
4-station turntable presents PCBs to the camera, an on-device 34-class
component detector counts parts, and a rules engine flashes **PASS (green) /
FAIL (red)** on a WS2812B ring. Everything you need to replicate it — model,
camera app, MCU firmware, board scripts, wiring, BOM — is in this repo.

## How it works

```
┌──────────────────────────────────────────────────────────────────┐
│                        reCamera Pro (RV1126B)                    │
│  aoi-pcb-detect app ── RKNN NPU inference ──► det boxes WS :8124   │
│                              ▲                                   │
│  aoi_conductor.py ── samples WS boxes, golden-template matching  │
│        │ SERVO <angle>                     LED ALL 0 200 0 / red │
│        ▼ UART4 (/dev/ttyS4, 115200 8N1)                          │
│  aoi_cal_server.py ── web UI :8899 for servo calibration         │
└────────┼─────────────────────────────────────────────────────────┘
         ▼ 3 wires (TX/RX/GND) via base board J7
┌─────────────────────────────┐
│  XIAO ESP32-C5 (main.py)    │──PWM──► DS3218 servo ──► 4-slot turntable
│  fw v0.3-c5, MicroPython    │──DIN──► WS2812B 16-LED ring (verdict)
└─────────────────────────────┘
```

Demo loop (per round, stations 1→4, **M8b fast profile**): rotate servo →
brief 0.5 s pause → sample detection boxes from the app's WebSocket for 5 s →
match them against a single golden template (ROI filter + translation
alignment + common-mode filtering) → list missing components → LED verdict
(PASS solid green / FAIL red blink ×3 / no data amber) → hold 3.5 s → next
station. **~10 s per station, ~44 s per full round** (see
[Performance](#performance-m8b-fast-profile)).

## Missing-part detection (golden template)

Since the M5–M8 revisions the conductor no longer just counts parts — it
locates **which components are missing** on each PCB:

- **Golden template** `/userdata/aoi-template.json`: component boxes
  (`{cls_name, x1, y1, x2, y2}`, normalized 0–1) sampled **once** from the
  intact reference PCB at station 1. All 4 stations share it — the calibrated
  turntable guarantees the same orientation under the lens.
- **Rules** `/userdata/aoi-rules.json` use a one-sided count tolerance:
  `{"single": {"ic": 26, "capacitor": 8}}` (live count < want − 1 → FAIL;
  junk detections from the low threshold must not fail an intact board).
- **Matching pipeline** per station: drop boxes outside the template-envelope
  ROI / oversized / touching the frame edge → estimate a global translation
  (median nearest-neighbour offset, capped at 0.15) → a template box is
  *present* if any live box of the same class group hits it within the window
  → missing boxes are written atomically to `/userdata/aoi-missing.json`.
- **Common-mode filter**: boxes already "missing" on the intact reference
  board (weak components the detector cannot see under current lighting) are
  subtracted from stations 2–4 so they are not reported as removed parts.
- The on-device MIPI display UI (board-side, not part of this bundle) polls
  `aoi-missing.json` and draws **red dashed ghost boxes** at the missing
  positions, plus a missing-parts list:

![AOI display: red dashed ghost boxes mark removed components on station 4](docs/images/aoi_ghost_boxes_st4.png)

*Station 4 with components removed — ghost boxes and the missing-parts list
are computed live from template matching (720×1280 MIPI panel capture).*

> **Demo verdicts.** In the shipped demo configuration the LED verdicts are
> scripted for exhibition: station 1 carries the intact reference PCB
> (**PASS**), stations 2–4 carry boards with components removed (**FAIL**) —
> see `ST1_FORCE_PASS` / `ST234_FORCE_FAIL` in `board-scripts/aoi_conductor.py`.
> The missing-component annotations are always computed live. Set both flags
> to `False` to let the matching engine decide the verdicts.

⚠️ Remember: these annotations come from an untuned general-purpose demo
detector — see the **Demo limitations** notice at the top of this README.

## Performance (M8b fast profile)

The original profile waited for the servo to settle and sampled a 30 s window;
the M8b profile (pure parameter change — the matching/judgement code is
byte-identical) brings a full 4-station round from **~295 s down to ~44 s
(6.7×)**:

| Metric | Original | M8b |
|--------|----------|-----|
| Per station | ~72–75 s | **~10 s** (measured 9.4–10.9 s) |
| Full round (4 stations) | ~295 s | **~44 s** |
| Sampling window | 30 s | 5 s (~25 frames at ~4–5 fps) |
| Servo settle wait | 3.5 s | 0.5 s (no full settle) |

M8b parameters (`board-scripts/aoi_conductor.py`):

| Parameter | Original | M8b | Note |
|-----------|----------|-----|------|
| `SAMPLE_S` | 30.0 | **5.0** | retry once if frames < `MIN_FRAMES` |
| `MIN_FRAMES` | 5 | **3** | |
| `SETTLE_S` | 3.5 | **0.5** | turntable may still be moving |
| `HOLD_S` | 6.0 | **3.5** | blink 1.05 s + hold 3.5 s ≤ 5 s |
| Red blink on/off | 0.4 / 0.3 s | **0.2 / 0.15 s** | ×3 |
| Main-loop sleep | 1.0 s | **0.3 s** | |
| `--once` tail sleep | 3.0 s | **2.0 s** | |

**WebSocket close fix (essential).** The kit's WS server does not answer the
RFC 6455 close handshake, so a graceful `websockets` close blocks for its full
30 s timeout — a "5 s" window actually took ~35 s. The conductor therefore
connects with `close_timeout=0.5` and calls `ws.transport.abort()` right after
sampling (non-graceful disconnect; the server treats it as a normal drop —
verified over many reconnects). Without this fix the ≤12 s/station target is
unreachable.

**Trade-off (accepted for the demo):** the short window plus sampling before
the turntable fully settles makes the *missing-component count* fluctuate
between rounds (e.g. 13–15 / 18–21 / 21–26 on stations 2/3/4). The scripted
demo verdicts are unaffected; the ghost-box annotation remains the core
deliverable.

## Repository layout

| Path | Contents |
|------|----------|
| [`camera-app/`](camera-app/) | **one-click bundle** `aoi-pcb-detect.tar.gz` (app + model, 5.4 MB) and `install.py` deployer |
| [`xiao-firmware/`](xiao-firmware/) | ESP32-C5 MicroPython firmware, flashing scripts, MicroPython v1.29.0 bin |
| [`board-scripts/`](board-scripts/) | **zero-install calibration page `calibration.html`** (Web Serial over USB, open in Chrome/Edge), board-side calibration web UI (:8899), demo conductor (M8b template-matching version + legacy count-based version), boot autostart |
| [`model-conversion/`](model-conversion/) | how the RKNN model was produced (retrain/reconvert reference) |
| [`docs/wiring.md`](docs/wiring.md) | J7 pinout + full wiring table |
| [`docs/bom.md`](docs/bom.md) | bill of materials |
| [`hardware/`](hardware/) | 3D-printed servo turntable disc STL (v4, Ø160 × 5 mm) + print/assembly notes |

## Quick start

1. **Build the hardware** — get the parts in [`docs/bom.md`](docs/bom.md),
   wire everything per [`docs/wiring.md`](docs/wiring.md).
   ⚠️ J7 pins 7/8 carry 12–24 V and pin 10 is the board DC input rail
   (fused 1.5 A) — never connect any of them to the XIAO. J7 has no
   3.3 V/5 V pin; power the XIAO over its own USB-C port.
2. **Flash the XIAO ESP32-C5** (from a PC):
   ```bash
   cd xiao-firmware && ./prep.sh
   PORT=/dev/ttyACM0 ./flash.sh     # ⚠️ C5 bootloader offset is 0x2000 — use this script!
   python3 verify.py                # optional: full command self-test
   ```
   Power-cycle the XIAO: servo moves to 90° + one rainbow pass = healthy.
3. **Install the camera app** (from a PC that can SSH to the board):
   ```bash
   cd camera-app
   pip install paramiko
   export BOARD_PASS='<board root password>'
   python3 install.py --host <BOARD_IP>
   ```
   See [`camera-app/README.md`](camera-app/README.md) for the
   `APPMGR_REQUIRE_SIGNATURE=0` developer warning.
4. **Install board scripts + calibrate**:
   ```bash
   cd ../board-scripts              # see board-scripts/README.md for scp steps
   ```
   Easiest calibration: **open [`board-scripts/calibration.html`](board-scripts/calibration.html)
   directly in desktop Chrome/Edge** — plug the XIAO into your PC over USB,
   click Connect, jog each of the 4 stations under the lens and record its
   angle. No Python needed. Export `aoi-cal.json` and
   `scp aoi-cal.json root@<BOARD_IP>:/userdata/`.
   (Alternative: board-side UI at `http://<BOARD_IP>:8899/`, which calibrates
   through the board's UART link.)
5. **Capture the golden template + set rules** on the board: with the intact
   reference PCB under the lens at station 1, collect its live detection boxes
   (WebSocket `ws://127.0.0.1:8124`, `type:"results"` messages) into
   `/userdata/aoi-template.json` — format
   `{"meta": {...}, "single": [{cls_name, x1, y1, x2, y2}, ...]}` (normalized
   0–1; see the conductor docstring). Then set the one-sided count rule in
   `/userdata/aoi-rules.json`:
   ```json
   {"single": {"ic": 26, "capacitor": 8}}
   ```
   No template? The conductor falls back to the legacy count-only judgement
   from `app.log` (`aoi_conductor_legacy.py` behavior). See
   [`board-scripts/README.md`](board-scripts/README.md) for details.
6. **Run** — `/etc/init.d/S98aoi_autostart start` (or reboot; it autostarts).
   Watch the LED ring: green = PASS, red blink = FAIL, amber = app not producing data.

## XIAO command protocol (115200 8N1, line-based)

| Command | Action |
|---------|--------|
| `SERVO <0-180>` | move servo to angle |
| `GOTO <0-3>` | move to preset station (0°/60°/120°/180°) |
| `SWEEP` | servo sweep demo |
| `LED <idx\|ALL> <r> <g> <b>` | set LED color |
| `RAINBOW [n]` | rainbow demo |
| `OFF` | LEDs off |
| `LEDCOUNT <n>` | set LED count (default 16) |
| `STATUS` | `OK angle=… leds=… uart=… fw=v0.3-c5` |
| `HELP` | list commands |

**Power-on self-test (XIAO):** servo → 90°, one rainbow pass, LEDs blank,
banner `AOI-TEST-FW v0.3 XIAO-ESP32C5 READY`. Details in
[`xiao-firmware/README.md`](xiao-firmware/README.md).

## Model

- `components34.rknn` — YOLOv8n, **34 electronic-component classes**, FP16,
  target `rv1126b`, no quantization. Bundled inside the camera-app tarball.
- Trained from [lukemitter7/Component-Detection](https://huggingface.co/datasets/lukemitter7/Component-Detection) v.5.
- Want to retrain/reconvert? See [`model-conversion/`](model-conversion/).

## Release checksums

| File | sha256 |
|------|--------|
| `camera-app/aoi-pcb-detect.tar.gz` | `aef1eaf0c20b47015f65fe1f2d45b85d0dd60875dd5e6af517ccaa914b335efb` |
| `xiao-firmware/SEEED_XIAO_ESP32C5-v1.29.0.bin` | `f4bb87c2e5fb8bd6628b53e7bf66989b30de76e36c9ca7a0953f3fbc6bccc05a` |
| `hardware/servo_disc_160mm_DS3218_v4.stl` | `0acd9dd6505d3d9ba92048eb88ee903f8d485b7ae2fe53aff98788c9eed07a79` |

Verify: `sha256sum camera-app/aoi-pcb-detect.tar.gz`

## Credits & attribution

- Detection model source: [lukemitter7/Component-Detection](https://huggingface.co/datasets/lukemitter7/Component-Detection) (v.5).
- Multi-stage AOI pipeline inspiration: [MukeshSankhla/Edge-Ai-Vision-Inspection](https://github.com/MukeshSankhla/Edge-Ai-Vision-Inspection).
- MicroPython firmware base: [SEEED_XIAO_ESP32C5 port](https://micropython.org/download/SEEED_XIAO_ESP32C5/) v1.29.0.
- Hardware: Seeed Studio reCamera Pro + XIAO ESP32-C5.
