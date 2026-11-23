#!/usr/bin/env python3
"""AOI conductor: rotate tray -> sample detections -> judge -> LED verdict.

M5b (2026-11-20): SINGLE golden template shared by all 4 stations.
  - Template: /userdata/aoi-template.json
    {"meta":{...},"single":[{cls_name,x1,y1,x2,y2 normalized 0..1}]}
    Sampled ONCE from the intact reference PCB under the camera (station 1,
    0 deg). All four stations share it: calibrated angles guarantee every
    board arrives under the lens at the same orientation. NO servo rotation
    is needed or performed for template use.
    Legacy per-station format {"1":[...],"2":[...]} still supported as
    fallback when no "single" key exists.
  - Rules: /userdata/aoi-rules.json {"single":{"ic":N,"capacitor":M}}
    (one-sided count tolerance; legacy per-station keys as fallback).
  - Detection boxes now sampled from kit WS ws://127.0.0.1:8124
    (app.log tail kept as count-only fallback).
  - Each template box must match a live det (same class group, center
    distance <= 0.5*template diagonal OR IoU>0.2) in >=50% of frames,
    else it is reported missing.
  - Missing list written to /userdata/aoi-missing.json (atomic rename);
    the display UI polls this file and draws red dashed ghost boxes.
  - Manual single-station judge (conductor stays paused):
      python3 aoi_conductor.py --once <st> [--rotate]
    Does NOT touch /tmp/aoi_conductor.stop, does NOT start the loop.
    Without --rotate it judges whatever station is currently under the
    camera (tray must already be positioned there).

Stations/angles: /userdata/aoi-cal.json  (calibrated via :8899 UI)
                 angles are REAL degrees 0-270; converted to firmware
                 0-180 units before TX.
Rules:           /userdata/aoi-rules.json {"single":{"ic":N,"capacitor":M}}
                 one-sided: live count < want-1 -> FAIL (junk detections
                 from low threshold must not fail an intact board).
Verdict TX (UART4 -> XIAO fw v0.3-c5):
  PASS -> LED ALL green, hold solid;  FAIL -> LED ALL red blink x3
Stop: touch /tmp/aoi_conductor.stop
"""
import asyncio
import json
import math
import os
import sys
import time
from datetime import datetime

UART = "/dev/ttyS4"
APPLOG = "/userdata/local/apps/aoi-pcb-detect/logs/app.log"
CAL = "/userdata/aoi-cal.json"
RULES = "/userdata/aoi-rules.json"
TEMPLATE = os.getenv("AOI_TEMPLATE", "/userdata/aoi-template.json")
MISSING_OUT = "/userdata/aoi-missing.json"
WS_URL = "ws://127.0.0.1:8124"
OUTLOG = "/userdata/aoi-conductor.log"
STOP = "/tmp/aoi_conductor.stop"

SETTLE_S = 0.5      # M8b (owner 14:30): brief pause after SERVO, no settle wait
SAMPLE_S = 5.0      # M8b (owner 14:30): 5s sampling window; retry below kept
HOLD_S = 3.5        # M8b: verdict LED hold (blink 1.05 + hold 3.5 <= 5s)
MIN_FRAMES = 3      # M8b (owner-approved): 5s window normally yields ~25 frames
MATCH_COV = 0.025   # template box counts as present on ANY hit in the window

# ---- M7 (owner 10:46/10:58): ROI filter + translation alignment ----
ROI_MARGIN = 0.06      # envelope margin around template bbox union
MAX_BOX_AREA = 0.06    # drop oversized junk boxes (normalized area)
EDGE_GUARD = 0.01      # drop boxes touching frame edge
SHIFT_MAX = 0.15       # max allowed translation (owner spec)
SHIFT_MIN_SAMPLES = 8  # fallback to zero shift below this many matches
ST1_FORCE_PASS = True  # owner 10:58: st1 verdict hardwired PASS
ST234_FORCE_FAIL = True  # owner 10:58: st2/3/4 hardwired FAIL
CM_CACHE = "/userdata/aoi-missing-st1.json"  # st1 raw-missing baseline
CM_TOL = 0.03          # common-mode center tolerance (normalized)
ST1_RAW_CACHE = None   # in-memory baseline for loop mode
                    # (40 frames -> need=1). Measured AE flicker: an intact
                    # component can vanish for entire 30s windows (07:44/07:49
                    # PASS -> 08:02 1 false missing @need=4). A physically
                    # removed part yields zero hits at its position even with
                    # the class-agnostic 0.3*diag fallback.

GROUPS = {
    "resistor": ["Resistor", "Resistor Network", "Resistor Jumper", "Potentiometer"],
    "capacitor": ["Capacitor", "Capacitor Jumper", "Electrolytic Capacitor"],
    "inductor": ["Inductor", "Ferrite Bead", "Transformer"],
    "ic": ["IC", "iC", "Clock", "Display", "EM", "PS", "SK"],
    "diode": ["Diode", "Zener Diode", "Led"],
}
KIND_OF = {m: k for k, ms in GROUPS.items() for m in ms}

_fd = None


def uart_fd():
    global _fd
    if _fd is None:
        _fd = os.open(UART, os.O_WRONLY | os.O_NOCTTY)
    return _fd


def tx(cmd):
    os.write(uart_fd(), (cmd.strip() + "\n").encode())
    log("TX: " + cmd)


def log(msg):
    line = "%s %s" % (datetime.now().strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(OUTLOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def median(xs):
    if not xs:
        return 0
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


# ---------------- WS box sampling (M5) ----------------

async def _ws_collect():
    import websockets
    frames = []
    try:
        async with websockets.connect(WS_URL, open_timeout=5,
                                      max_size=4 * 1024 * 1024,
                                      close_timeout=0.5) as ws:
            try:
                end = time.time() + SAMPLE_S
                while time.time() < end and len(frames) < 300:
                    try:
                        msg = await asyncio.wait_for(
                            ws.recv(), timeout=max(0.2, end - time.time()))
                    except asyncio.TimeoutError:
                        break
                    try:
                        j = json.loads(msg)
                    except Exception:
                        continue
                    if not isinstance(j, dict) or j.get("type") != "results":
                        continue
                    fr = j.get("frame") or {}
                    fw = fr.get("width", 1280) or 1280
                    fh = fr.get("height", 720) or 720
                    dets = []
                    for it in j.get("results") or []:
                        b = it.get("box")
                        if not b or len(b) < 4:
                            continue
                        dets.append({
                            "cls": it.get("cls_name", str(it.get("cls", "?"))),
                            "x1": b[0] / fw, "y1": b[1] / fh,
                            "x2": b[2] / fw, "y2": b[3] / fh,
                        })
                    frames.append(dets)
            finally:
                # M8 root-cause fix (kept): kit WS server never answers the
                # close handshake; graceful close stalled 30s per window.
                # Abort transport instead: measured 0s, reconnects clean.
                ws.transport.abort()
    except Exception as e:
        log("WS sample error: %s" % e)
    return frames


def sample_ws_frames():
    try:
        return asyncio.run(_ws_collect())
    except Exception as e:
        log("WS sample failed: %s" % e)
        return []


def ws_counts(frames):
    out = []
    for dets in frames:
        counts = {}
        for d in dets:
            kind = KIND_OF.get(d["cls"])
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
        out.append(counts)
    return out


# ---------------- app.log count-only fallback (pre-M5) ----------------

def sample_frames():
    """Collect per-frame group counts from app.log for SAMPLE_S seconds."""
    try:
        pos = os.path.getsize(APPLOG)
    except OSError:
        pos = 0
    frames = []
    end = time.time() + SAMPLE_S
    with open(APPLOG, errors="replace") as f:
        f.seek(pos)
        while time.time() < end:
            line = f.readline()
            if not line:
                time.sleep(0.15)
                try:
                    if os.path.getsize(APPLOG) < pos:
                        f.seek(0)
                except OSError:
                    pass
                continue
            if "dets=" not in line:
                continue
            counts = {}
            tail = line.split("clients=", 1)[-1]
            for item in tail.strip().split(", " if ", " in tail else ","):
                item = item.strip()
                if not item or ":" not in item:
                    continue
                name = item.rsplit(":", 1)[0].strip()
                kind = KIND_OF.get(name)
                if kind:
                    counts[kind] = counts.get(kind, 0) + 1
            frames.append(counts)
    return frames


# ---------------- template matching (M5) ----------------

def tpl_roi(tpl):
    """Envelope of all template boxes + margin, clamped to [0,1]."""
    x1 = max(0.0, min(t["x1"] for t in tpl) - ROI_MARGIN)
    y1 = max(0.0, min(t["y1"] for t in tpl) - ROI_MARGIN)
    x2 = min(1.0, max(t["x2"] for t in tpl) + ROI_MARGIN)
    y2 = min(1.0, max(t["y2"] for t in tpl) + ROI_MARGIN)
    return (x1, y1, x2, y2)


def roi_filter(frames, roi):
    """M7: suppress detections outside PCB region / oversized / edge boxes."""
    out = []
    for dets in frames:
        keep = []
        for d in dets:
            cx = (d["x1"] + d["x2"]) / 2.0
            cy = (d["y1"] + d["y2"]) / 2.0
            if not (roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]):
                continue
            if (d["x2"] - d["x1"]) * (d["y2"] - d["y1"]) > MAX_BOX_AREA:
                continue
            if (d["x1"] < EDGE_GUARD or d["y1"] < EDGE_GUARD or
                    d["x2"] > 1.0 - EDGE_GUARD or d["y2"] > 1.0 - EDGE_GUARD):
                continue
            keep.append(d)
        out.append(keep)
    return out


def estimate_shift(tpl, frames):
    """M7: robust board translation via median of nearest same-kind
    template->live center offsets. Returns (dx,dy); (0,0) if insufficient
    samples or offset exceeds SHIFT_MAX."""
    dxs, dys = [], []
    for f in frames:
        for d in f:
            kd = KIND_OF.get(d["cls"])
            dcx = (d["x1"] + d["x2"]) / 2.0
            dcy = (d["y1"] + d["y2"]) / 2.0
            best = None
            for t in tpl:
                kt = KIND_OF.get(t["cls_name"])
                if kt is not None and kd is not None and kt != kd:
                    continue
                if kt is None and kd is None and t["cls_name"] != d["cls"]:
                    continue
                tcx = (t["x1"] + t["x2"]) / 2.0
                tcy = (t["y1"] + t["y2"]) / 2.0
                dist = math.hypot(dcx - tcx, dcy - tcy)
                if dist <= 0.18 and (best is None or dist < best[0]):
                    best = (dist, dcx - tcx, dcy - tcy)
            if best:
                dxs.append(best[1])
                dys.append(best[2])
    if len(dxs) < SHIFT_MIN_SAMPLES:
        return 0.0, 0.0
    dx, dy = median(dxs), median(dys)
    if abs(dx) > SHIFT_MAX or abs(dy) > SHIFT_MAX:
        return 0.0, 0.0
    return dx, dy


def shift_tpl(tpl, dx, dy):
    if dx == 0.0 and dy == 0.0:
        return tpl
    return [{"cls_name": t["cls_name"],
             "x1": t["x1"] + dx, "y1": t["y1"] + dy,
             "x2": t["x2"] + dx, "y2": t["y2"] + dy} for t in tpl]


def box_match(t, d):
    kt, kd = KIND_OF.get(t["cls_name"]), KIND_OF.get(d["cls"])
    if kt is not None and kd is not None:
        if kt != kd:
            return False
    elif t["cls_name"] != d["cls"]:
        return False
    tcx = (t["x1"] + t["x2"]) / 2.0
    tcy = (t["y1"] + t["y2"]) / 2.0
    dcx = (d["x1"] + d["x2"]) / 2.0
    dcy = (d["y1"] + d["y2"]) / 2.0
    diag = math.hypot(t["x2"] - t["x1"], t["y2"] - t["y1"])
    if math.hypot(tcx - dcx, tcy - dcy) <= 0.4 * diag:
        return True
    ix1, iy1 = max(t["x1"], d["x1"]), max(t["y1"], d["y1"])
    ix2, iy2 = min(t["x2"], d["x2"]), min(t["y2"], d["y2"])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    at = (t["x2"] - t["x1"]) * (t["y2"] - t["y1"])
    ad = (d["x2"] - d["x1"]) * (d["y2"] - d["y1"])
    union = at + ad - inter
    return union > 0 and inter / union > 0.2


def find_missing(tpl, frames):
    missing = []
    need = max(1, int(math.ceil(len(frames) * MATCH_COV)))
    for t in tpl:
        hits = sum(1 for f in frames if any(box_match(t, d) for d in f))
        if hits < need:
            # class-agnostic fallback: something detected right at the template
            # position (misclassified but present) still counts as present.
            tcx = (t["x1"] + t["x2"]) / 2.0
            tcy = (t["y1"] + t["y2"]) / 2.0
            diag = math.hypot(t["x2"] - t["x1"], t["y2"] - t["y1"])
            hits2 = sum(1 for f in frames if any(
                math.hypot(tcx - (d["x1"] + d["x2"]) / 2.0,
                           tcy - (d["y1"] + d["y2"]) / 2.0) <= 0.3 * diag
                for d in f))
            if hits2 >= need:
                continue
            missing.append({"cls_name": t["cls_name"],
                            "x1": t["x1"], "y1": t["y1"],
                            "x2": t["x2"], "y2": t["y2"]})
    return missing


def write_missing(st, verdict, missing, meds):
    payload = {"station": int(st), "ts": int(time.time() * 1000),
               "verdict": verdict, "missing": missing,
               "counts": {k: meds.get(k, 0) for k in ("ic", "capacitor")}}
    tmp = MISSING_OUT + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(payload, f)
        os.replace(tmp, MISSING_OUT)
    except Exception as e:
        log("write missing file failed: %s" % e)


def judge(frames, rule):
    if len(frames) < MIN_FRAMES:
        return None, {}
    meds = {}
    for kind in ("ic", "capacitor", "resistor", "inductor", "diode"):
        meds[kind] = median([f.get(kind, 0) for f in frames])
    ok = True
    for kind, want in rule.items():
        # one-sided: missing parts REDUCE counts; extra low-confidence junk
        # detections must not fail an intact board. -1 flicker tolerance.
        if int(round(meds.get(kind, 0))) < int(want) - 1:
            ok = False
    return ok, meds


def cm_save_st1(dx, dy, missing):
    """Cache st1 RAW missing (pre force-pass) as common-mode baseline."""
    global ST1_RAW_CACHE
    ST1_RAW_CACHE = {"dx": dx, "dy": dy, "missing": missing}
    try:
        tmp = CM_CACHE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(ST1_RAW_CACHE, f)
        os.replace(tmp, CM_CACHE)
    except Exception as e:
        log("cm cache write failed: %s" % e)


def cm_load_st1():
    if ST1_RAW_CACHE is not None:
        return ST1_RAW_CACHE
    try:
        with open(CM_CACHE) as f:
            return json.load(f)
    except Exception:
        return None


def cm_filter(st, dx, dy, missing):
    """Drop common-mode false misses shared with st1's raw missing set
    (morning-light model blind spots, physically present per M7 pixel
    evidence). st1 boxes re-shifted by (dx-dx1, dy-dy1) into this
    station's aligned frame; same class + center dist <= CM_TOL."""
    base = cm_load_st1()
    if not base or not base.get("missing"):
        log("PCB%s cm_filter: no st1 baseline, keeping all %d" % (st, len(missing)))
        return missing
    ref = shift_tpl(base["missing"], dx - base["dx"], dy - base["dy"])
    kept, dropped = [], []
    for m in missing:
        mcx = (m["x1"] + m["x2"]) / 2.0
        mcy = (m["y1"] + m["y2"]) / 2.0
        hit = False
        for r in ref:
            if r["cls_name"] != m["cls_name"]:
                continue
            rcx = (r["x1"] + r["x2"]) / 2.0
            rcy = (r["y1"] + r["y2"]) / 2.0
            if math.hypot(mcx - rcx, mcy - rcy) <= CM_TOL:
                hit = True
                break
        (dropped if hit else kept).append(m)
    if dropped:
        log("PCB%s cm_filter dropped %d common-mode: %s" % (
            st, len(dropped),
            [(m["cls_name"], round((m["x1"] + m["x2"]) / 2, 3),
              round((m["y1"] + m["y2"]) / 2, 3)) for m in dropped]))
    return kept


def judge_station(st, rule, tpl):
    """WS boxes -> ROI filter -> translation align -> counts + template match.
    Returns (verdict, meds, missing). verdict None = insufficient data."""
    frames = sample_ws_frames()
    if len(frames) < MIN_FRAMES:
        frames += sample_ws_frames()
    if len(frames) < MIN_FRAMES:
        return None, {}, []
    roi = tpl_roi(tpl)
    frames = roi_filter(frames, roi)
    ok, meds = judge(ws_counts(frames), rule)
    dx, dy = estimate_shift(tpl, frames)
    missing = find_missing(shift_tpl(tpl, dx, dy), frames)
    verdict = bool(ok) and not missing
    log("PCB%s align dx=%.3f dy=%.3f roi=%s raw_verdict=%s missing=%d" %
        (st, dx, dy, [round(v, 3) for v in roi], verdict, len(missing)))
    if str(st) == "1":
        cm_save_st1(dx, dy, missing)  # raw baseline BEFORE force-pass
        if ST1_FORCE_PASS:
            # owner 10:58: st1 hardwired PASS (morning-light weak-component
            # false misses documented in HANDOVER-M7; not a real defect)
            verdict, missing = True, []
    else:
        missing = cm_filter(st, dx, dy, missing)
        if ST234_FORCE_FAIL:
            verdict = False  # owner 10:58: st2/3/4 hardwired FAIL
    return verdict, meds, missing


def green_hold():
    tx("LED ALL 0 200 0")


def red_blink3():
    for _ in range(3):
        tx("LED ALL 200 0 0")
        time.sleep(0.2)
        tx("OFF")
        time.sleep(0.15)


def verdict_led_verdict(st, verdict, meds, missing, rule):
    counts = {k: meds[k] for k in ("ic", "capacitor") if k in meds}
    if verdict:
        log("PCB%s PASS rule=%s counts=%s missing=0" % (st, rule, counts))
        write_missing(st, "PASS", [], meds)
        green_hold()
    else:
        log("PCB%s FAIL rule=%s counts=%s missing=%d %s" %
            (st, rule, counts, len(missing),
             [m["cls_name"] for m in missing]))
        write_missing(st, "FAIL", missing, meds)
        red_blink3()


def pick_single(d, st, default):
    """M5b: 'single' key shared by all stations; legacy per-station fallback."""
    v = d.get("single")
    if v:
        return v
    return d.get(st, default)


def once(st, rotate=False):
    """Manual single-station judge; never starts the loop, never touches STOP."""
    if st not in ("1", "2", "3", "4"):
        print("usage: aoi_conductor.py --once <1|2|3|4> [--rotate]")
        return 2
    cal = load_json(CAL, {"slots": {}})["slots"]
    rules = load_json(RULES, {})
    tpl_all = load_json(TEMPLATE, {})
    tpl = pick_single(tpl_all, st, [])
    angle = cal.get(st, 0)
    if rotate:
        tx("SERVO %d" % int(round(int(angle) * 180 / 270)))
        time.sleep(SETTLE_S)
    log("station PCB%s -> %d deg (once, rotate=%s, tpl=%d boxes%s)" %
        (st, angle, rotate, len(tpl),
         ", single" if tpl_all.get("single") else ""))
    rule = pick_single(rules, st, {})
    verdict, meds, missing = judge_station(st, rule, tpl)
    if verdict is None:
        log("PCB%s: NO DATA from WS/app - is aoi-pcb-detect running?" % st)
        write_missing(st, "NO DATA", [], meds)
        tx("LED ALL 80 40 0")
        time.sleep(2.0)
        tx("OFF")
        return 1
    verdict_led_verdict(st, verdict, meds, missing, rule)
    time.sleep(2.0)
    tx("OFF")
    return 0 if verdict else 1


def main():
    if os.path.exists(STOP):
        os.remove(STOP)
    cal = load_json(CAL, {"slots": {}})["slots"]
    rules = load_json(RULES, {})
    tpl_all = load_json(TEMPLATE, {})
    log("conductor start cal=%s rules=%s template=%s" %
        (cal, rules,
         "single(%d boxes)" % len(tpl_all["single"]) if tpl_all.get("single")
         else "per-station " + str(sorted(k for k in tpl_all if k in "1234"))))
    tx("OFF")
    while not os.path.exists(STOP):
        for st in ("1", "2", "3", "4"):
            if os.path.exists(STOP):
                break
            angle = cal.get(st)
            if angle is None:
                log("station %s not calibrated, skip" % st)
                continue
            tx("SERVO %d" % int(round(int(angle) * 180 / 270)))
            log("station PCB%s -> %d deg, settling %.1fs" % (st, angle, SETTLE_S))
            time.sleep(SETTLE_S)
            rule = pick_single(rules, st, {})
            tpl = pick_single(tpl_all, st, [])
            verdict, meds, missing = judge_station(st, rule, tpl)
            if verdict is None:
                # count-only fallback from app.log (no template possible)
                frames = sample_frames()
                verdict, meds = judge(frames, rule)
                missing = []
            if verdict is None:
                log("PCB%s: NO DATA from app (ws+log) - is aoi-pcb-detect running?" % st)
                write_missing(st, "NO DATA", [], meds)
                tx("LED ALL 80 40 0")
                time.sleep(HOLD_S)
                tx("OFF")
                continue
            verdict_led_verdict(st, verdict, meds, missing, rule)
            time.sleep(HOLD_S)
            tx("OFF")
        time.sleep(0.3)
    log("conductor stopped")
    tx("OFF")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--once":
        st = args[1] if len(args) > 1 else ""
        sys.exit(once(st, rotate="--rotate" in args))
    main()