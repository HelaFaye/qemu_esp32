#!/usr/bin/env python3
"""The emulated half of the GPIO validation: boot the app on the emulated SuperMini with
the logic analyzer on GPIO1-10, record until two passes are done, and write the second
pass as the real analyzer's channels would be: D0-D9 at 12 MHz (la/la.py sr).

    capture.py FLASH.bin WORKDIR [--rate 12e6] [--icount SHIFT]

WORKDIR/emulated.vcd (everything from boot, ns), WORKDIR/emulated.sr (pass 1 alone, from
1 ms before its first sync pulse; PulseView: File > Open) and WORKDIR/window (that
window's START:END in seconds, for la.py --window).
--icount runs QEMU with -icount shift=SHIFT,sleep=off, so the CPU's own timing (the delay and
burst segments) is instruction-counted rather than host-timed.

The recording runs from boot (la-file on the command line) and the pass is cut out by its
sync pulses afterwards: with sleep=off the second between passes takes almost no host
time, so starting the analyzer when the console says a pass is done would race the next
one. It fails unless the pass has its 9 sync pulses and every channel moves.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "firmware"))
sys.path.insert(0, os.path.join(ROOT, "la"))
from boards import boot  # noqa: E402
from capture import read_vcd  # noqa: E402

PINS = range(1, 11)                             # GPIO1-10: D0-D9
SEGMENTS = 9                                    # sync pulses a pass
PASS_GAP = 0.1                                  # s: syncs further apart are another pass
LEAD, PASS_LEN = 1e-3, 30e-3                    # s: the window around a pass
SYNC_MIN, SYNC_MAX = 4e-6, 10e-6                # s: a sync pulse's high time


def passes(rises):
    """Sync pulses' rising edges grouped into passes."""
    out = []
    for t in rises:
        if out and t - out[-1][-1] < PASS_GAP:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("flash")
    p.add_argument("work")
    p.add_argument("--rate", type=float, default=12e6)   # an FX2 analyzer on 10 channels
    p.add_argument("--icount", type=int)
    a = p.parse_args()
    os.makedirs(a.work, exist_ok=True)
    vcd = os.path.abspath(os.path.join(a.work, "emulated.vcd"))
    mask = sum(1 << n for n in PINS)
    extra = ["-global", "driver=esp32s3.gpio,property=la-pins,value=%d" % mask,
             "-global", "driver=esp32s3.gpio,property=la-file,value=%s" % vcd,
             # each pin's drive and pull too: la.py draws the analog edges from them
             "-global", "driver=esp32s3.gpio,property=la-drive,value=on"]
    if a.icount is not None:
        extra += ["-icount", "shift=%d,sleep=off" % a.icount]
    node = boot("esp32s3-supermini", a.flash, a.work, name="gpio-validate", extra=extra)
    try:
        if not node.wait_for(r"gpio-validate: pass 1 done", 240):
            sys.exit("no two whole passes:\n" + node.log()[-2000:])
        # Close the recording (it flushes): stop() kills QEMU, which would lose its tail
        node.qmp("qom-set", path="/machine/soc/gpio", property="la-file", value="")
    finally:
        node.stop()

    cap = read_vcd(vcd)
    sync = cap.changes["GPIO1"]
    # Sync pulses are 5 us high (the app's start-up also pulses GPIO1: gpio_reset_pin()'s
    # pull-up, 3 us; leave such out)
    rises = [t for (t, l), (t1, _) in zip(sync[1:], sync[2:] + [(1e9, 0)])
             if l == 1 and SYNC_MIN <= t1 - t <= SYNC_MAX]
    groups = passes(rises)
    if len(groups) < 2 or len(groups[1]) != SEGMENTS:
        sys.exit("pass 1 should have %d sync pulses; the passes have %s"
                 % (SEGMENTS, [len(g) for g in groups]))
    t0 = groups[1][0] - LEAD
    window = "%.9f:%.9f" % (t0, t0 + PASS_LEN)
    with open(os.path.join(a.work, "window"), "w") as f:
        f.write(window + "\n")
    quiet = [n for n in PINS if not cap.window(t0, t0 + PASS_LEN).edges("GPIO%d" % n)]
    if quiet:
        sys.exit("no edges in pass 1 on " + ", ".join("GPIO%d" % n for n in quiet))

    sr = os.path.join(a.work, "emulated.sr")
    m = ",".join("GPIO%d=D%d" % (n, n - 1) for n in PINS)
    la = os.path.join(ROOT, "la", "la.py")
    subprocess.run([sys.executable, la, "sr", vcd, sr, "--rate", str(a.rate), "--map", m,
                    "--window", window], check=True)
    subprocess.run([sys.executable, la, "edges", vcd, "--window", window], check=True)


if __name__ == "__main__":
    main()
