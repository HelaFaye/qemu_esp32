#!/usr/bin/env python3
"""Boot spi-slave-contract on the emulated ESP32-S3 with an EXI host on SPI2 (patch 0044) and
check the ESP-IDF spi_slave driver's contract, stage by stage (main.c says what each covers).

    firmware/spi-slave-contract/check.py FLASH.bin WORKDIR [--hz 27000000] [--only STAGE ...]

Without -icount: two stages time the firmware against the host (the early transfer before the
slave arms, the transfer while interrupts are off), so virtual time must follow real time.
Turnaround times are printed as a distribution, in virtual time: they are not measurements
of a real ESP32-S3, and nothing here claims a deterministic response time.
"""
import argparse
import os
import re
import socket
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from boards import boot  # noqa: E402

ESP_OK, ESP_ERR_NO_MEM, ESP_ERR_INVALID_ARG, ESP_ERR_TIMEOUT = 0, 0x101, 0x102, 0x107


class ExiHost:
    """esp32s3.exi-host's chardev protocol (patch 0044; firmware/exi-slave/README.md)."""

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

    def level(self):
        return int(self.ask("int").split()[1])

    def waitint(self, level, ns):
        r = self.ask("waitint %d %d" % (level, ns)).split()
        return r[0] == "int", int(r[-1][2:])


class Run:
    def __init__(self, node, host, hz):
        self.node, self.h, self.hz, self.fails = node, host, hz, 0

    def check(self, what, ok, detail=""):
        print("  %s  %s%s" % ("ok  " if ok else "FAIL", what, "" if ok or not detail else "  (%s)" % detail))
        self.fails += 0 if ok else 1

    def wait(self, line, timeout=60):
        m = self.node.wait_for(r"contract: " + line, timeout)
        if m is None:
            raise SystemExit("no 'contract: %s' in the log:\n%s" % (line, self.node.log()[-3000:]))
        return m

    def report(self, stage, timeout=60):
        """The key=value pairs of the stage's report line."""
        m = self.wait(re.escape(stage) + r" ((?:\w+=\S+ ?)+)\r?\n", timeout)
        return dict(kv.split("=", 1) for kv in m.group(1).split())

    def xfer(self, data):
        return self.h.xfer(self.hz, data)

    def send(self, data, tries=200):
        """A transfer the way the driver asks a host to: wait for READY, then clock; if the
        slave had not armed yet (READY still low from the last transfer, say), the transfer
        is ignored by it, so try again. Returns (armed, MISO bytes, t)."""
        for k in range(tries):
            got, tw = self.h.waitint(0, 2_000_000_000)
            armed, back, t = self.xfer(data)
            if os.environ.get("CONTRACT_TRACE"):
                print("        send %s: try %d READY %s at %d, armed %s at %d" % (data[:4].hex(), k, got, tw, armed, t))
            if armed:
                return armed, back, t
            self.h.ask("wait 50000")
        return armed, back, t


def framing(r):
    r.wait("framing ready")
    a, _, _ = r.send(bytes.fromhex("aabbccdd"))
    b, _, _ = r.send(bytes.fromhex("11223344"))
    v = r.report("framing")
    r.check("CS frames: both armed, two transactions, not one", a and b and v["e1"] == "0" and v["e2"] == "0", v)
    r.check("... each its own length (two 4-byte frames, not one 64-bit transaction)",
            v["len1"] == v["len2"] and int(v["len1"]) in (31, 32), v)
    r.check("... each with its own frame's bytes", v["rx1"].startswith("aabbccdd") and v["rx2"].startswith("11223344"), v)


def ready(r):
    r.wait("ready early")
    lvl = r.h.level()
    armed, back, _ = r.xfer(bytes.fromhex("deadbeef"))
    r.check("early: READY not asserted before the slave is armed", lvl == 1, "READY %d" % lvl)
    r.check("... a transfer then is not taken (the host sees an unarmed slave)", not armed, back.hex())
    r.wait("ready armed")
    got, _ = r.h.waitint(0, 2_000_000_000)
    armed, _, _ = r.send(bytes.fromhex("5a5a5a5a"))
    v = r.report("ready")
    r.check("armed: READY goes low, and the host's transfer after it is taken", got and armed and v["e"] == "0", v)
    r.check("... with its bytes, not the early transfer's", v["rx"] == "5a5a5a5a" and v["len"] == "32", v)
    r.check("... and only it: no second result", int(v["extra"]) == ESP_ERR_TIMEOUT, v)
    r.wait("ready never")
    got, _ = r.h.waitint(0, 300_000_000)
    r.check("never armed: a host waiting for READY times out", not got)
    r.wait("ready never-done")


def translen(r):
    r.wait("translen ready")
    r.send(bytes(range(1, 5)))
    r.send(bytes(range(1, 9)))
    r.send(bytes(range(1, 13)))
    v = r.report("translen")
    r.check("exact (8 bytes into 8): trans_len 64", v["exact"] == "64", v)
    r.check("nothing is written past the descriptor, short, exact or overlong (canaries intact)",
            v["canary"] == "111", v)
    r.check("an overlong transfer delivers the first 8 bytes", v["rx_over"][:16] == "0102030405060708", v)
    # Not asserted: the docs say trans_len saturates at length; the S3's HAL never gives the
    # peripheral that length, and the HAL comment says a short transfer counts its bits
    # (not one less). What the silicon reports is a board measurement; this records the model.
    print("        UNVERIFIED (S3 silicon decides; docs: short 32, overlong 64): model gives"
          " short %s, overlong %s" % (v["short"], v["over"]))


def align(r):
    # A version that takes a transaction it should refuse has it completed first
    taken = int(r.report("align_taken")["n"])
    drained = None
    for _ in range(taken):
        r.send(bytes(range(0x41, 0x49)))
    if taken:
        drained = r.report("align_drained")
    r.wait("align ready")
    armed, back, _ = r.send(bytes(range(0x51, 0x59)))
    v = r.report("align")
    # The driver's rules differ by major version (main.c says where in each): only the
    # reviewed ones are accepted, so a new driver cannot pass unread
    major = int(v["idf"].split(".")[0])
    if major == 5:
        r.check("ESP-IDF %s: rx buffer off its word refused (ESP_ERR_INVALID_ARG)" % v["idf"],
                int(v["odd_addr"]) == ESP_ERR_INVALID_ARG, v)
        r.check("... and a length not a whole number of bytes refused (ESP_ERR_INVALID_ARG)",
                int(v["odd_bits"]) == ESP_ERR_INVALID_ARG and v["taken"] == "0", v)
    elif major == 6:
        r.check("ESP-IDF %s: rx buffer off the DMA alignment refused without ALIGN_AUTO"
                " (ESP_ERR_NO_MEM, from the priv-buffer setup's ESP_ERR_INVALID_STATE)" % v["idf"],
                int(v["odd_addr"]) == ESP_ERR_NO_MEM, v)
        r.check("... and a 12-bit length taken (v6 does not check whole bytes), alone",
                int(v["odd_bits"]) == 0 and v["taken"] == "1", v)
        r.check("... it completes as itself once the host clocks it",
                drained is not None and drained["bits_done"] == "0", drained)
        # Not asserted: what a 12-bit transaction gets. The S3's HAL gives the peripheral no
        # length and the RX descriptor is rounded up to 4 bytes; the silicon decides.
        if drained:
            print("        UNVERIFIED (S3 silicon decides): the 12-bit transaction reports"
                  " trans_len %s; rx then %s" % (drained["bits_len"], drained["rx"]))
    else:
        r.check("ESP-IDF %s: the DMA buffer rules are reviewed for this version" % v["idf"], False, v)
    r.check("6 bytes (not a multiple of 4) and a tx buffer off its word: taken", v["six"] == "0" and v["done"] == "0", v)
    r.check("... it receives its 6 bytes", v["rx"][:12] == "515253545556", v)
    # Not asserted: past a 6-byte buffer. ESP-IDF rounds the RX DMA descriptor up to 4 bytes
    # (spi_common.c, spicommon_dma_desc_setup_link) and the S3's HAL gives the peripheral no
    # length; spi_slave.c says the peripheral stops the DMA anyway. The silicon decides.
    print("        UNVERIFIED (S3 silicon decides; docs require multiples of 4): model writes"
          " %s past the 6 bytes (bytes 6-7 now %s), trans_len %s" % (
              "nothing" if v["canary"] == "1" else "2 bytes", v["rx"][12:16], v["len"]))
    r.check("... and sends the tx buffer from its odd address", armed and back[:6] == bytes(range(0x71, 0x77)), back.hex())


def ownership(r):
    r.wait("ownership ready")
    for data in ("a1a2a3a4", "b1b2b3b4", "c1c2c3c4"):
        r.send(bytes.fromhex(data))
    v = r.report("ownership")
    r.check("queue_size 2: two waiting plus the armed one are taken, a fourth refused (ESP_ERR_TIMEOUT)",
            v["qa"] == "0" and v["qb"] == "0" and v["qc"] == "0" and int(v["qd_full"]) == ESP_ERR_TIMEOUT, v)
    r.check("no result before a transfer (ESP_ERR_TIMEOUT)", int(v["g0"]) == ESP_ERR_TIMEOUT, v)
    r.check("results are the queued descriptors, the same pointers, in order",
            v["g1"] == "0" and v["g2"] == "0" and v["first_is_a"] == "1" and v["second_is_b"] == "1", v)
    r.check("... each holding its transfer, all three received",
            v["rx1"] == "a1a2a3a4" and v["rx2"] == "b1b2b3b4" and v["rx3"] == "c1c2c3c4", v)
    r.check("retrieval is mandatory: the third result, not retrieved while the result queue "
            "(queue_size deep) was full, is dropped", int(v["g3_lost"]) == ESP_ERR_TIMEOUT, v)
    r.wait("ownership-again ready")
    r.send(bytes.fromhex("d1d2d3d4"))
    v = r.report("ownership-again")
    r.check("once retrieved, the queue takes the fourth, which completes as itself",
            v["qd"] == "0" and v["g"] == "0" and v["is_d"] == "1", v)


def isrcore(r):
    for name, cores in (("auto", "2"), ("core0", "1")):
        r.wait("isrcore %s ready" % name)
        r.send(bytes.fromhex("01020304"))
        v = r.report("isrcore " + name)
        r.check("ISR %s: callbacks on core %s (init on core %s)" % (
            name, {"2": "1", "1": "0"}[cores], v.get("task_core")),
            v["e"] == "0" and v["task_core"] == "1" and v["cb_cores"] == cores, v)
    r.wait("isrcore starve ready")
    time.sleep(0.6)                      # inside the firmware's 1.5 s with interrupts off
    armed, _, _ = r.xfer(bytes.fromhex("0a0b0c0d"))
    v = r.report("isrcore starve")
    r.check("interrupts off on the ISR's core: the transfer happens (armed before)", armed)
    r.check("... but its completion waits for them: none while off, after it once on",
            v["e"] == "0" and v["while_off"] == "0" and int(v["after_on_us"]) >= 0, v)


def callbacks(r):
    v = r.report("callbacks")
    r.check("post_setup_cb and post_trans_cb ran in interrupt context, every time",
            int(v["count"]) > 0 and v["not_isr"] == "0", v)
    # Not asserted: how long they took. Without -icount (two stages need virtual time to follow
    # real time) CCOUNT includes the host's scheduling; it is not the chip's cycles.
    print("        callbacks: %s calls; the longest %s cycles of CCOUNT (no -icount: not the"
          " chip's timing)" % (v["count"], v["max_cycles"]))


def turnaround(r):
    r.wait("turnaround ready")
    times, bad = [], 0
    for k in range(30):
        for _ in range(200):
            armed, _, t_hdr = r.xfer(bytes(8))
            if armed:
                break
            r.h.ask("wait 50000")
        got, t_ready = r.h.waitint(0, 20_000_000)
        armed_p, data, _ = r.xfer(bytes(32))
        released, _ = r.h.waitint(1, 20_000_000)
        ok = got and armed_p and released and data == bytes((k + i) & 0xFF for i in range(32))
        bad += not ok
        if got:
            times.append((t_ready - t_hdr) / 1000)
    r.wait("turnaround done")
    r.check("30 header/READY/payload exchanges, each payload right", bad == 0, "%d bad" % bad)
    if times:
        q = statistics.quantiles(times, n=20)
        print("        turnaround, header CS high to READY low (virtual us): min %.1f median %.1f"
              " p95 %.1f max %.1f" % (min(times), statistics.median(times), q[18], max(times)))


STAGES = [("framing", framing), ("ready", ready), ("translen", translen), ("align", align),
          ("ownership", ownership), ("isrcore", isrcore), ("callbacks", callbacks),
          ("turnaround", turnaround)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("flash")
    p.add_argument("work")
    p.add_argument("--hz", type=int, default=27000000)
    a = p.parse_args()
    os.makedirs(a.work, exist_ok=True)
    sock = os.path.abspath(os.path.join(a.work, "exi.sock"))
    if os.path.exists(sock):
        os.unlink(sock)
    extra = ["-chardev", "socket,id=exi,path=%s,server=on,wait=off" % sock,
             "-device", "esp32s3.exi-host,chardev=exi,spi=2,int-pin=14"]
    node = boot("esp32s3-supermini", a.flash, a.work, name="spi-slave-contract", extra=extra)
    r = None
    try:
        if not node.wait_for(r"contract: start", 120):
            sys.exit("spi-slave-contract didn't start:\n" + node.log()[-2000:])
        r = Run(node, ExiHost(sock), a.hz)
        print("spi-slave contract at %d Hz (ESP-IDF spi_slave, emulated ESP32-S3)" % a.hz)
        for name, fn in STAGES:
            print(" %s" % name)
            fn(r)
        r.wait("end")
    finally:
        node.stop()
    print("spi-slave contract: %s" % ("all checks passed" if not r.fails else "%d FAILED" % r.fails))
    sys.exit(1 if r.fails else 0)


if __name__ == "__main__":
    main()
