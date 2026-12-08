#!/usr/bin/env python3
"""The emulated half of the GPIO validation: boot the app on the emulated SuperMini with
the logic analyzer on GPIO1-10, wait for one whole pass, and write it as the real
analyzer's channels would be: D0-D9 at 24 MHz (la/la.py sr).

    capture.py FLASH.bin WORKDIR [--rate 24e6] [--icount SHIFT]

WORKDIR/emulated.vcd (every edge, ns) and WORKDIR/emulated.sr (PulseView: File > Open).
--icount runs QEMU with -icount shift=SHIFT,sleep=off, so the CPU's own timing (the delay and
burst segments) is instruction-counted rather than host-timed.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "firmware"))
from boards import boot  # noqa: E402

PINS = range(1, 11)                             # GPIO1-10: D0-D9


def main():
    p = argparse.ArgumentParser()
    p.add_argument("flash")
    p.add_argument("work")
    p.add_argument("--rate", type=float, default=24e6)
    p.add_argument("--icount", type=int)
    a = p.parse_args()
    os.makedirs(a.work, exist_ok=True)
    vcd = os.path.abspath(os.path.join(a.work, "emulated.vcd"))
    mask = sum(1 << n for n in PINS)
    extra = ["-global", "driver=esp32s3.gpio,property=la-pins,value=%d" % mask]
    if a.icount is not None:
        extra += ["-icount", "shift=%d,sleep=off" % a.icount]
    node = boot("esp32s3-supermini", a.flash, a.work, name="gpio-validate", extra=extra)
    try:
        # Exactly one pass, as a real capture triggered on D0: from the idle second
        # after pass 0 to the end of pass 1
        if not node.wait_for(r"gpio-validate: pass 0 done", 120):
            sys.exit("the app didn't start:\n" + node.log()[-2000:])
        node.qmp("qom-set", path="/machine/soc/gpio", property="la-file", value=vcd)
        if not node.wait_for(r"gpio-validate: pass 1 done", 120):
            sys.exit("no whole pass:\n" + node.log()[-2000:])
        node.qmp("qom-set", path="/machine/soc/gpio", property="la-file", value="")
    finally:
        node.stop()
    sr = os.path.join(a.work, "emulated.sr")
    m = ",".join("GPIO%d=D%d" % (n, n - 1) for n in PINS)
    subprocess.run([sys.executable, os.path.join(ROOT, "la", "la.py"), "sr", vcd, sr,
                    "--rate", str(a.rate), "--map", m], check=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "la", "la.py"), "edges", vcd], check=True)


if __name__ == "__main__":
    main()
