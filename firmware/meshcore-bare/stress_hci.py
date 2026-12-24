#!/usr/bin/env python3
"""Connect, pair and disconnect a meshcore-bare node's phone many times, each time with a
notification waiting to go out: the moment node0 aborted in workflow run 51494947981
(attempt 1), repeated.

ESP-IDF's UART HCI transport (the emulator flavor's) holds one outbound packet and asserts
when a second sender finds it taken:
    assert failed: ... hci_uart.c:208   (ble_transport_to_ll_acl_impl)
NimBLE sends ACL data under ble_hs_lock and HCI commands under another lock, so the two
can meet in it. They meet when a phone connects to a node with a response queued while
it was away: the firmware's mesh_runtime task sends it (ble_gatts_notify_custom, ACL)
within 10 ms, while the host task pairs (LE Rand, LE Long Term Key Request Reply, the
resolving list and advertising: HCI commands). bluetooth/nimble_hci_uart_lock makes the
transport take one sender at a time.

One node. Its phone pairs and sets its clock, as two_nodes.py's do; the node then sends its
advert over LoRa, which this script, a radio on the air hub, records. Each cycle: the
recorded frame goes out on the air again; the node hears it and queues the packet's log for
its phone (a 0x88 push, 119 bytes); the phone connects and pairs, the node sends the push,
and the phone disconnects. After the first pairing the phone sends no commands, so the
firmware's command path (companion_rx) stays idle: its response queue, drained by two
tasks without a lock, is a separate firmware race this script keeps out of the way.

    stress_hci.py FLASH.bin WORKDIR [CYCLES]
Passes when every cycle completes and the node never panics or resets. A pass shows only
that no collision aborted the node in these cycles: how often the two senders meet depends
on host timing. bluetooth/nimble_hci_uart_lock/check.py is the deterministic check that
the fix is linked.
"""
import asyncio
import os
import re
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "bluetooth"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "radio"))
from airhub import AIR_TX, MAGIC  # noqa: E402
from boards import boot  # noqa: E402
from two_nodes import ADDRESSES, FATAL, Radio, free_port  # noqa: E402
from phone import Phone  # noqa: E402

RX_LINE = r"radio rx wire=\d+"
TX_END_LINE = r"sx1262: tx="            # Logged once a transmission ends and RX is re-armed
PUSH_LINE = r"BLE TX length=119 code=0x88"


class AirTap:
    """A radio on the air hub: keeps the frames it hears, and sends frames."""

    def __init__(self):
        self.frames = []

    async def open(self, port):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        asyncio.ensure_future(self._read())

    async def _read(self):
        buf = b""
        while True:
            data = await self.reader.read(4096)
            if not data:
                return
            buf += data
            while len(buf) >= 6:
                magic, n = struct.unpack_from("<IH", buf)
                if magic != MAGIC:
                    buf = buf[1:]
                    continue
                if len(buf) < 6 + n:
                    break
                self.frames.append(buf[:6 + n])
                buf = buf[6 + n:]

    def send(self, frame):
        """A heard frame, sent again as this radio's own transmission."""
        self.writer.write(frame[:6] + bytes([AIR_TX]) + frame[7:])


def count(rx, log):
    return len(re.findall(rx, log))


def main():
    flash, work = sys.argv[1], sys.argv[2]
    cycles = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    os.makedirs(work, exist_ok=True)
    air = free_port()
    hub = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "..", "radio", "airhub.py"),
                            "--port", str(air), "--log"],
                           stderr=open(os.path.join(work, "airhub.log"), "w"))
    time.sleep(1)
    radio = Radio()
    tap = AirTap()
    radio.run(tap.open(air))
    port = free_port()
    controller = radio.run(radio.world.attach_hci("tcp-server:127.0.0.1:%d" % port,
                                                  address=ADDRESSES[0], name="node0"))
    node = boot("meshcore-bare", flash, work, name="node0", air=air, hci=port)
    done, error = 0, None
    try:
        if not node.wait_for(r"sx1262: init=ok", 60):
            raise SystemExit("node0: radio not up")

        async def wait_until(test, what, timeout=20):
            deadline = asyncio.get_running_loop().time() + timeout
            while not test():
                if re.search(FATAL, node.log()):
                    raise RuntimeError("cycle %d: node0 panicked or reset (%s)" % (done + 1, what))
                if asyncio.get_running_loop().time() > deadline:
                    raise RuntimeError("cycle %d: %s" % (done + 1, what))
                await asyncio.sleep(0.02)

        async def run():
            nonlocal done
            p = Phone(radio.world, "AA:BB:CC:00:00:01", name="Phone0")
            await p.start()
            address = ADDRESSES[0] + "/P"                   # The nodes' addresses are public
            await asyncio.wait_for(p.connect(address), 30)
            if not await p.set_time():
                raise RuntimeError("set time: no OK")
            await wait_until(lambda: tap.frames, "no advert on the air")   # About 1 s later
            advert = tap.frames[0]
            await asyncio.wait_for(p.connection.disconnect(), 10)
            for _ in range(cycles):
                await asyncio.sleep(0.3)                    # The node advertises again
                # The hub passes a frame on as it starts: wait out every transmission of
                # the node's the tap has heard (a radio transmitting hears nothing)
                await wait_until(lambda: count(TX_END_LINE, node.log()) >= len(tap.frames),
                                 "node0's radio still transmitting")
                pushes = count(PUSH_LINE, node.log())
                heard = count(RX_LINE, node.log())
                tap.send(advert)
                await wait_until(lambda: count(RX_LINE, node.log()) > heard,
                                 "node0 did not hear the frame")
                await asyncio.wait_for(p.connect(address), 30)   # Pairs: the push goes out
                await wait_until(lambda: count(PUSH_LINE, node.log()) > pushes,
                                 "node0 did not send the queued push")
                await asyncio.wait_for(p.connection.disconnect(), 10)
                done += 1
        try:
            radio.run(run(), timeout=120 + 30 * cycles)
        except Exception as e:
            error = e
    finally:
        node.stop()
        hub.kill()
        try:
            open(os.path.join(work, "node0-hci.txt"), "w").write(controller.trace_text(400))
        except Exception:
            pass

    log = node.log()
    bad = re.search(FATAL, log)
    ok = error is None and done == cycles and not bad
    print("cycles: %d of %d%s" % (done, cycles, "" if error is None else "; %r" % error))
    if bad:
        i = log.find(bad.group(0))
        print("FATAL in node0's log:\n%s" % log[max(0, i - 1500):i + 1000])
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
