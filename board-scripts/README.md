# board-scripts — scripts running on the reCamera Pro

These run **on the board** (reCamera OS, busybox userland), not on your PC.

| File | Install to | Purpose |
|------|-----------|---------|
| `aoi_cal_server.py` | `/userdata/aoi_cal_server.py` | servo calibration web UI on port **8899** |
| `aoi_conductor.py`  | `/userdata/aoi_conductor.py` | main demo loop (M8b): rotate → sample WS detections → golden-template match → missing-part list → LED verdict |
| `aoi_conductor_legacy.py` | (reference only) | original count-based conductor (tails `app.log`, exact median-count rules) — kept for reference/rollback |
| `S98aoi_autostart`  | `/etc/init.d/S98aoi_autostart` (chmod +x) | power-on autostart for both scripts + UART/GPIO setup |

## Install (from a PC with SSH access to the board)

```bash
scp aoi_cal_server.py aoi_conductor.py root@<BOARD_IP>:/userdata/
scp S98aoi_autostart root@<BOARD_IP>:/etc/init.d/
ssh root@<BOARD_IP> 'chmod +x /etc/init.d/S98aoi_autostart && /etc/init.d/S98aoi_autostart start'
```

## aoi_cal_server.py — calibration web UI (:8899)

Open `http://<BOARD_IP>:8899/` in a browser on the same network. The page is
**bilingual (Chinese / English)** — it defaults to English; use the
中文 / EN toggle at the top right to switch instantly (the choice is
remembered in `localStorage`). Jog the
servo with a slider (±1°/±5° nudge), rotate each of the 4 PCB slots under the
camera lens, and click **📍 Record current angle** to record the angle. Calibration is
persisted to `/userdata/aoi-cal.json`:

```json
{"slots": {"1": 45, "2": 90, "3": 135, "4": 180}}
```

Only whitelisted commands (`STATUS`, `HELP`, `SERVO 0-180`, `GOTO 0-3`) are
forwarded to the XIAO over `/dev/ttyS4`.

## aoi_conductor.py — demo loop (M8b, template matching)

For each calibrated station 1→4:

1. `SERVO <angle>` over UART4, brief **0.5 s** pause (M8b does not wait for
   full servo settle).
2. Sample detection boxes from the app's WebSocket (`ws://127.0.0.1:8124`,
   `type:"results"` messages) for **5 s** (needs ≥3 frames; one retry window
   if the dark AE phase yields too few). `app.log` tail kept as count-only
   fallback when no template exists.
3. Match against the **single golden template** `/userdata/aoi-template.json`
   (sampled once from the intact reference PCB; format in the script
   docstring): ROI filter (template envelope + 0.06 margin, drop oversized /
   edge-touching boxes) → translation alignment (median nearest-neighbour
   offset, cap 0.15) → per-box presence check → **missing-component list**
   written atomically to `/userdata/aoi-missing.json`. A common-mode filter
   subtracts boxes already missing on the intact reference board.
   One-sided count rule `/userdata/aoi-rules.json`:
   ```json
   {"single": {"ic": 26, "capacitor": 8}}
   ```
4. Verdict over UART → XIAO LED ring: **PASS** = solid green hold ·
   **FAIL** = red blink ×3 (0.2 s on / 0.15 s off) · **no app data** = amber.
   Hold 3.5 s, then next station.

**Demo verdicts:** the shipped configuration scripts the verdicts for
exhibition — `ST1_FORCE_PASS = True` (station 1 = intact reference PCB) and
`ST234_FORCE_FAIL = True` (stations 2–4 = boards with components removed).
The missing-part annotation is always computed live; set both flags to
`False` to use the matching engine's own verdicts.

**Timing (M8b fast profile):** ~10 s per station, ~44 s per full round
(original profile: ~72–75 s / ~295 s). Key parameters: `SAMPLE_S=5.0`,
`MIN_FRAMES=3`, `SETTLE_S=0.5`, `HOLD_S=3.5`, main-loop sleep 0.3 s.
The judgement/matching code is byte-identical to the 30 s-window version —
only timing parameters changed. Trade-off: missing counts fluctuate between
rounds (short window + unsettled turntable); demo verdicts are unaffected.

**WebSocket close fix:** the kit WS server does not answer the close
handshake, so a graceful close blocks ~30 s per window. The conductor uses
`close_timeout=0.5` and `ws.transport.abort()` after sampling — keep this
when modifying the script, or every station silently takes 30 s longer.

Manual single-station judge (loop stays paused):
`python3 aoi_conductor.py --once <1|2|3|4> [--rotate]`.

Stop gracefully: `touch /tmp/aoi_conductor.stop`. Logs: `/userdata/aoi-conductor.log`.
Deployed-file checksum (sha256, first 16): `40e06ec45270b97c`.

## aoi_conductor_legacy.py — original count-based loop

The pre-template version: settle 3.5 s → tail `app.log` for 4 s → median
counts per group (`ic`, `capacitor`, `resistor`, `inductor`, `diode`) must
match the per-station rule **exactly** (`{"1": {"ic": 3, "capacitor": 2}}`).
Kept for reference; install as `/userdata/aoi_conductor.py` to roll back.

## S98aoi_autostart — boot behavior

`start` (also runs at boot via busybox init): exports GPIO201 (external LED)
high, sets `/dev/ttyS4` to 115200 raw, starts cal server + conductor if not
already running (idempotent, /proc-scanning because busybox pgrep is unreliable).
The detection app itself is auto-restored by appmgr's boot_restore — not by
this script.

```bash
/etc/init.d/S98aoi_autostart start|stop|restart
# logs: /userdata/aoi-autostart.log, /userdata/aoi_cal_server.log, /userdata/aoi-conductor-boot.log
```
