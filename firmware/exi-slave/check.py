#!/usr/bin/env python3
"""Boot exi-slave on the emulated ESP32-S3 with an EXI host on SPI2, and run the two-phase
reads a GameCube would: header, wait for INT low, payload, INT high again.

    firmware/exi-slave/check.py FLASH.bin WORKDIR [--hz 27000000] [--icount 2] [--reads 6]

Checks every payload byte against the firmware's pattern, the status bytes, INT, and the
firmware's own report of each transfer's length. Prints each read's turnaround: from the
header's last bit (CS high) to INT low, in virtual time. With --icount that is instruction-
counted CPU time, not a measurement of a real ESP32-S3.
"""
import argparse
import os
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from boards import boot  # noqa: E402


class ExiHost:
    def __init__(self, path, timeout=60):
        end = time.time() + timeout
        while True:
            try:
                self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.s.connect(path)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.2)
        self.f = self.s.makefile("rw", buffering=1)

    def ask(self, cmd):
        self.f.write(cmd + "\n")
        self.f.flush()
        return self.f.readline().strip()

    def xfer(self, hz, data):
        r = self.ask("xfer %d %s" % (hz, data.hex())).split()
        assert r[0] == "ok", r
        return r[1] == "1", bytes.fromhex(r[2]), int(r[3][2:])

    def waitint(self, level, ns):
        r = self.ask("waitint %d %d" % (level, ns)).split()
        return r[0] == "int", int(r[-1][2:])


def pattern(lba, n):
    return bytes((lba * 31 + i * 7) & 0xFF for i in range(n))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("flash")
    p.add_argument("work")
    p.add_argument("--hz", type=int, default=27000000)
    p.add_argument("--icount", type=int)
    p.add_argument("--reads", type=int, default=6)
    a = p.parse_args()
    os.makedirs(a.work, exist_ok=True)
    sock = os.path.abspath(os.path.join(a.work, "exi.sock"))
    if os.path.exists(sock):
        os.unlink(sock)
    extra = ["-chardev", "socket,id=exi,path=%s,server=on,wait=off" % sock,
             "-device", "esp32s3.exi-host,chardev=exi,spi=2,int-pin=14"] + os.environ.get("EXI_QEMU_EXTRA", "").split()
    if a.icount is not None:
        extra += ["-icount", "shift=%d,sleep=off" % a.icount]
    node = boot("esp32s3-supermini", a.flash, a.work, name="exi-slave", extra=extra)
    failures = 0
    try:
        if not node.wait_for(r"exi-slave: ready", 120):
            sys.exit("exi-slave didn't start:\n" + node.log()[-2000:])
        h = ExiHost(sock)
        for k in range(a.reads):
            lba, count = 1000 + 37 * k, 1 + k % 2
            hdr = bytes([0x10, count]) + lba.to_bytes(4, "big") + b"\0\0"
            # Phase A; the slave may not be armed yet the first time: retry as Swiss would poll
            for _ in range(200):
                armed, status, t_hdr = h.xfer(a.hz, hdr)
                if armed:
                    break
                h.ask("wait 50000")
            ok_status = armed and status[:2] == b"\xa7\xf1"
            got_int, t_int = h.waitint(0, 20_000_000)
            armed_b, data, _ = h.xfer(a.hz, bytes(count * 512))
            released, _ = h.waitint(1, 20_000_000)
            good = ok_status and got_int and armed_b and data == pattern(lba, count * 512) and released
            failures += not good
            print("read %d: lba %d x%d: %s; status %s; turnaround %.1f us (virtual)"
                  % (k, lba, count, "ok" if good else "FAIL", status[:4].hex(),
                     (t_int - t_hdr) / 1000))
        full = r"exi-slave: read lba \d+ x\d: (4096|8192) bits out"
        node.wait_for(full, 30, after=a.reads - 1)      # the last report follows the last read
        reports = node.count(full)
        print("firmware reports with the full length: %d of %d" % (reports, a.reads))
        failures += reports != a.reads
    finally:
        node.stop()
    print("exi-slave: all reads ok" if not failures else "exi-slave: %d FAILED" % failures)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
