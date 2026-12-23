#!/usr/bin/env python3
"""Boot exi-slave on the emulated ESP32-S3 with an EXI host on SPI2, and run reads as a
GameCube host would under protocol v2 (main.c): a header session, polls until the status
says ready, then the payload clocked in that same chip-select session.

    firmware/exi-slave/check.py FLASH.bin WORKDIR [--hz 27000000] [--icount 2] [--reads 6]

Every session uses the EXI host's sel/clk/desel (patch 0047), one chip select across the
status and the payload. Every third read first declines a ready payload (deselects after the
8 status bytes) and polls again. Checks every payload byte against the firmware's pattern,
the status bytes and sequence numbers, the number of polls (READY_AFTER_POLLS), INT low while
the payload is ready, and the firmware's own reports. Prints each read's turnaround: from the
header session's CS high to the status that said ready, in virtual time. With --icount that
is instruction-counted CPU time, not a measurement of a real ESP32-S3.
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

    def sel(self):
        r = self.ask("sel").split()
        assert r[0] == "ok", r
        return r[1] == "1"

    def clk(self, hz, data):
        r = self.ask("clk %d %s" % (hz, data.hex())).split()
        assert r[0] == "ok", r
        return bytes.fromhex(r[1]), int(r[2][2:])

    def desel(self):
        r = self.ask("desel").split()
        assert r[0] == "ok", r
        return int(r[1]), int(r[2][2:])

    def level(self):
        return int(self.ask("int").split()[1])

    def waitint(self, level, ns):
        r = self.ask("waitint %d %d" % (level, ns)).split()
        return r[0] == "int", int(r[-1][2:])


def pattern(lba, n):
    return bytes((lba * 31 + i * 7) & 0xFF for i in range(n))


READY_AFTER_POLLS = 3                   # main.c
STATE_IDLE, STATE_PREPARING, STATE_READY = 0, 1, 2


def session(h, hz, header):
    """One 8-byte status session; (status, t at CS high), or (None, t) if the slave wasn't
    armed (no A7 F1: it is between transactions)."""
    armed = h.sel()
    status, _ = h.clk(hz, header)
    _, t = h.desel()
    return (status if armed and status[:2] == b"\xa7\xf1" else None), t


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
        if not node.wait_for(r"exi-slave: ready, protocol v2", 120):
            sys.exit("exi-slave didn't start:\n" + node.log()[-2000:])
        h = ExiHost(sock)
        poll = bytes(8)
        last_seq = None
        declines = 0
        for k in range(a.reads):
            lba, count = 1000 + 37 * k, 1 + k % 2
            decline = k % 3 == 2
            problems = []
            hdr = bytes([0x10, count]) + lba.to_bytes(4, "big") + b"\0\0"
            # The header; the slave may not be armed yet: retry as a polling host would
            for _ in range(200):
                status, t_hdr = session(h, a.hz, hdr)
                if status:
                    break
                h.ask("wait 50000")
            if not status or status[3] != STATE_IDLE:
                problems.append("header status %s" % (status.hex() if status else "none"))
            elif last_seq is not None and status[2] != (last_seq + 1) & 0xFF:
                problems.append("seq %d after %d" % (status[2], last_seq))
            last_seq = status[2] if status else last_seq
            # Poll until ready; take the payload in the same chip select
            preparing, data, t_ready, int_low, declined = 0, None, None, None, False
            for _ in range(400):
                armed = h.sel()
                st, t = h.clk(a.hz, poll)
                if not armed or st[:2] != b"\xa7\xf1":
                    h.desel()
                    h.ask("wait 20000")
                    continue
                if st[2] != (last_seq + 1) & 0xFF:
                    problems.append("seq %d after %d" % (st[2], last_seq))
                last_seq = st[2]
                if st[3] == STATE_READY:
                    if t_ready is None:
                        t_ready = t
                    int_low = h.level() == 0
                    if decline and not declined:
                        h.desel()           # decline: the slave must arm the payload again
                        declined = True
                        declines += 1
                        continue
                    data, _ = h.clk(a.hz, bytes(count * 512))
                    h.desel()
                    break
                h.desel()
                if st[3] == STATE_PREPARING:
                    preparing += 1
                else:
                    problems.append("state %d while waiting" % st[3])
            released, _ = h.waitint(1, 20_000_000)
            if preparing != READY_AFTER_POLLS:
                problems.append("%d preparing polls" % preparing)
            if data != pattern(lba, count * 512):
                problems.append("payload")
            if not int_low:
                problems.append("INT not low while ready")
            if not released:
                problems.append("INT not released")
            failures += bool(problems)
            print("read %d: lba %d x%d%s: %s; turnaround %s us (virtual)"
                  % (k, lba, count, ", declined once" if declined else "",
                     "ok" if not problems else "FAIL " + "; ".join(problems),
                     "%.1f" % ((t_ready - t_hdr) / 1000) if t_ready else "-"))
        full = r"exi-slave: read lba \d+ x\d: (4096|8192) bits out"
        node.wait_for(full, 30, after=a.reads - 1)      # the last report follows the last read
        reports = node.count(full)
        print("firmware reports with the full length: %d of %d" % (reports, a.reads))
        failures += reports != a.reads
        seen = node.count(r"exi-slave: ready payload declined: 64 bits")
        print("firmware reports of a declined payload (64 bits): %d of %d" % (seen, declines))
        failures += seen != declines
    finally:
        node.stop()
    print("exi-slave: all reads ok" if not failures else "exi-slave: %d FAILED" % failures)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
