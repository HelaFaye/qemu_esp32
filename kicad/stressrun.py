#!/usr/bin/env python3
"""Run firmware on a board read from KiCad, under a stress profile, and give a verdict.

This is what the KiCad action plugin (kicad/plugin/) starts, out of KiCad's own Python:
it reads the design with kiboard.py, boots the image in qemu_esp32 with the profile's
noise, watches the serial log, and writes a verdict with its reasons.

    kicad/stressrun.py board.kicad_pcb flash.bin profile.json [--workdir DIR] [--json OUT]

The profile (JSON):

    {"duration_s": 20,                       # how long to run
     "expect": ["app_main started"],         # each must appear in the serial log
     "fail": ["Guru Meditation", "abort()"], # none may (these two are always checked)
     "no_reboot": true,                      # a reset ends the run, and fails it
     "bus_noise": [{"devices": ["u2"], "ber": 1e-6, "nack": 0, "burst": 1}],
     "pin_glitch": [{"pin": 3, "rate": 5, "width_us": 1}],
     "noiserate": {"file": "rates.json", "devices": {"SP2_MISO": "u2"}},
     "screens_at_s": [5]}                    # extra captures; the end is always captured

Every display on the board (the models kiboard knows: ILI9341/9488, ST7789/7735/7796,
GC9A01, SSD1306, SH1106) is captured at the end of the run and at any `screens_at_s`, as
PNG files in the work directory, with their size and how many colours they hold: one
colour is reported as blank.

`noiserate` takes the ber and nack per victim net from a kicad/noiserate.py --json
result, for the devices named. Device names are the ids kiboard gives the board's parts
(usually reference designators: u2, j1);
an unknown one is refused before booting. The verdict is about this emulated run only:
it is not a measurement of the board.
"""
import argparse
import json
import os
import re
import struct
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "firmware"))
sys.path.insert(0, HERE)

ALWAYS_FAIL = ["Guru Meditation", r"abort\(\) was called", "Backtrace:", "assert failed",
               "Task watchdog got triggered"]
KEYS = {"duration_s", "expect", "fail", "no_reboot", "bus_noise", "pin_glitch", "noiserate",
        "screens_at_s"}
DISPLAY_MODELS = ("ili9341", "ili9488", "st7789", "st7735", "st7796", "gc9a01", "ssd1306", "sh1106")


def load_profile(profile, base_dir="."):
    """Check a profile and fill its defaults. Raises ValueError on anything unknown."""
    unknown = set(profile) - KEYS
    if unknown:
        raise ValueError("unknown profile keys: %s" % ", ".join(sorted(unknown)))
    out = {"duration_s": float(profile.get("duration_s", 10)),
           "expect": list(profile.get("expect", [])),
           "fail": ALWAYS_FAIL + [p for p in profile.get("fail", []) if p not in ALWAYS_FAIL],
           "no_reboot": bool(profile.get("no_reboot", True)),
           "bus_noise": [], "pin_glitch": [],
           "screens_at_s": sorted(float(t) for t in profile.get("screens_at_s", []))}
    if out["duration_s"] <= 0:
        raise ValueError("duration_s must be positive")
    for t in out["screens_at_s"]:
        if not 0 <= t < out["duration_s"]:
            raise ValueError("screens_at_s %g is outside the run (0 to %g s)" % (t, out["duration_s"]))
    for pattern in out["expect"] + out["fail"]:
        re.compile(pattern)
    for i, n in enumerate(profile.get("bus_noise", [])):
        if not n.get("devices"):
            raise ValueError("bus_noise[%d] names no devices" % i)
        out["bus_noise"].append({"devices": list(n["devices"]), "ber": float(n.get("ber", 0)),
                                 "nack": float(n.get("nack", 0)), "burst": int(n.get("burst", 1)),
                                 "source": "profile"})
    if "noiserate" in profile:
        nr = profile["noiserate"]
        path = nr["file"] if os.path.isabs(nr["file"]) else os.path.join(base_dir, nr["file"])
        rates = json.load(open(path))
        for net, device in sorted(nr.get("devices", {}).items()):
            row = rates.get("victims", {}).get(net)
            if row is None or "ber" not in row:
                raise ValueError("noiserate: no rate for net %s in %s (run noiserate.py with "
                                 "--edges and --window)" % (net, nr["file"]))
            out["bus_noise"].append({"devices": [device], "ber": row["ber"], "nack": row["nack"],
                                     "burst": 1, "source": "noiserate %s" % net})
    for i, g in enumerate(profile.get("pin_glitch", [])):
        out["pin_glitch"].append({"pin": int(g["pin"]), "rate": float(g.get("rate", 0)),
                                  "width_us": int(g.get("width_us", 1))})
        if out["pin_glitch"][-1]["rate"] < 0:
            raise ValueError("pin_glitch[%d] rate must not be negative" % i)
    for n in out["bus_noise"]:
        for k in ("ber", "nack"):
            if not 0 <= n[k] <= 1:
                raise ValueError("bus_noise %s %s=%g is not a probability" % (n["devices"], k, n[k]))
    return out


def device_ids(args):
    """The ids of the devices in QEMU arguments (kiboard's names for the board's parts)."""
    ids = []
    for a in args:
        m = re.search(r"(?:^|,)id=([^,]+)", a)
        if m:
            ids.append(m.group(1))
    return ids


def displays(args):
    """The ids of the display devices in QEMU arguments."""
    out = []
    for a in args:
        model = a.split(",", 1)[0]
        m = re.search(r"(?:^|,)id=([^,]+)", a)
        if model in DISPLAY_MODELS and m:
            out.append(m.group(1))
    return out


def png_bytes(width, height, rgb):
    """An RGB image as PNG bytes (no Pillow): 8-bit truecolour, one filter-0 row each."""
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def colour_count(rgb, limit=4096):
    """Distinct colours (stops counting at limit)."""
    seen = set()
    for i in range(0, len(rgb) - 2, 3):
        seen.add(rgb[i:i + 3])
        if len(seen) >= limit:
            break
    return len(seen)


def capture(node, device, workdir, at_s):
    """One display's screen: a PNG beside the logs, with its size and colours."""
    ppm = os.path.join(workdir, "screen-%s-%gs.ppm" % (device, at_s))
    try:
        w, h, rgb = node.screendump(ppm, device=device)
    except Exception as e:                                   # noqa: BLE001
        return {"device": device, "at_s": at_s, "error": str(e)}
    png = ppm[:-4] + ".png"
    with open(png, "wb") as f:
        f.write(png_bytes(w, h, rgb[:w * h * 3]))
    os.remove(ppm)
    colours = colour_count(rgb[:w * h * 3])
    return {"device": device, "at_s": at_s, "path": png, "width": w, "height": h,
            "colours": colours, "blank": colours <= 1}


def noise_args(profile, ids):
    """QEMU arguments for the profile's noise; refuses devices the board does not have."""
    import boards
    args = []
    for i, n in enumerate(profile["bus_noise"]):
        missing = [d for d in n["devices"] if d not in ids]
        if missing:
            raise ValueError("bus_noise names %s, not on this board (it has: %s)"
                             % (", ".join(missing), ", ".join(ids) or "none"))
        args += boards.bus_noise("stress_noise%d" % i, *n["devices"], ber=n["ber"],
                                 nack=n["nack"], burst=n["burst"], seed=1 + i)
    for i, g in enumerate(profile["pin_glitch"]):
        args += boards.pin_glitch("stress_glitch%d" % i, g["pin"], rate=g["rate"],
                                  width_us=g["width_us"], seed=1 + i)
    return args


def verdict(log, profile, exited, exit_code):
    """Pass or fail, with reasons, from the serial log and how QEMU ended."""
    reasons = []
    found = [p for p in profile["fail"] if re.search(p, log)]
    for p in found:
        reasons.append("failure pattern seen: %s" % p)
    missing = [p for p in profile["expect"] if not re.search(p, log)]
    for p in missing:
        reasons.append("expected line not seen: %s" % p)
    if exited:
        reasons.append("QEMU ended early (exit %s)%s" % (
            exit_code, ": a reset, with no_reboot" if profile["no_reboot"] else ""))
    return {"pass": not reasons, "reasons": reasons, "failures_seen": found,
            "expected_missing": missing}


def run(board_path, flash, profile, workdir):
    import boards
    import kiboard
    b = kiboard.board_from(board_path)
    if not b.machine:
        return {"pass": False, "reasons": ["nothing to emulate on this board"],
                "board_report": b.report(), "devices": []}
    ids = device_ids(b.args)
    screens_on = displays(b.args)
    extra = noise_args(profile, ids)
    node = boards.boot("kicad:" + board_path, flash, workdir, name="stress",
                       no_reboot=profile["no_reboot"], extra=extra)
    start = time.time()
    exited = False
    screens = []
    pending = list(profile["screens_at_s"])
    try:
        while time.time() - start < profile["duration_s"]:
            if node.proc.poll() is not None:
                exited = True
                break
            while pending and time.time() - start >= pending[0]:
                at = pending.pop(0)
                screens += [capture(node, d, workdir, at) for d in screens_on]
            time.sleep(0.2)
        counters = {}
        if not exited:
            screens += [capture(node, d, workdir, round(time.time() - start, 1)) for d in screens_on]
        if not exited:
            for i, _ in enumerate(profile["bus_noise"]):
                try:
                    counters["stress_noise%d" % i] = node.noise("stress_noise%d" % i)
                except Exception as e:                       # noqa: BLE001
                    counters["stress_noise%d" % i] = {"error": str(e)}
            for i, _ in enumerate(profile["pin_glitch"]):
                try:
                    counters["stress_glitch%d" % i] = node.glitch("stress_glitch%d" % i)
                except Exception as e:                       # noqa: BLE001
                    counters["stress_glitch%d" % i] = {"error": str(e)}
        log = node.log()
        exit_code = node.proc.poll()
    finally:
        node.stop()
    out = verdict(log, profile, exited, exit_code)
    out.update({"ran_s": round(time.time() - start, 2), "devices": ids,
                "board_report": b.report(), "noise": profile["bus_noise"],
                "glitches": profile["pin_glitch"], "counters": counters,
                "displays": screens_on, "screens": screens,
                "log_tail": log.splitlines()[-40:], "workdir": workdir,
                "note": "An emulated run under the given profile, not a measurement of the board."})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", help=".kicad_pcb or netlist")
    ap.add_argument("flash", help="merged flash image")
    ap.add_argument("profile", help="stress profile JSON")
    ap.add_argument("--workdir", help="where QEMU's logs go (default: a new temporary directory)")
    ap.add_argument("--json", help="write the verdict and its details")
    a = ap.parse_args(argv)
    try:
        profile = load_profile(json.load(open(a.profile)),
                               base_dir=os.path.dirname(os.path.abspath(a.profile)))
        result = run(os.path.abspath(a.board), os.path.abspath(a.flash), profile,
                     a.workdir or tempfile.mkdtemp(prefix="stressrun-"))
    except (ValueError, OSError) as e:
        result = {"pass": False, "reasons": ["could not run: %s" % e]}
    if a.json:
        json.dump(result, open(a.json, "w"), indent=1)
    print("PASS" if result["pass"] else "FAIL")
    for r in result["reasons"]:
        print("  " + r)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
