# exi-slave — a GameCube Serial Port 2 slave on the emulated ESP32-S3

A minimal ESP-IDF app for testing an SP2 (EXI channel 2, device 0) device's SPI slave path in
the emulator. The `esp32s3.exi-host` QEMU device is only a test-side GP-SPI master: it does
not emulate the GameCube EXI controller, EXI DMA, or channel arbitration. The real SP2 address
is channel 2, device 0. It is the transport half of AllTheFish's unified-slave architecture: no SD card,
no Wi-Fi.

- **SPI2** is an ESP-IDF `spi_slave` on its IO_MUX pins: CS GPIO10, SCLK GPIO12, data in
  GPIO11, data out GPIO13. It runs in mode 0 with DMA.
- **INT** is GPIO14, open drain with the internal pull-up, active low.

## Protocol v2

Readiness travels in the status, so a host can work by polling and never needs INT. Dolphin,
for one, drives EXI channel 2's interrupt from SP1. The contract is in AllTheFish's
`docs/engineering/sp2-p4-bridge-contract.md`.

1. **Every session starts with an 8-byte exchange.** The host clocks a header: opcode,
   count, LBA (big-endian) and 2 pad bytes. Meanwhile the slave sends its status: `A7 F1`, a
   sequence number counting sessions, the state, the last write's result (0 none yet, 1
   matched, 2 mismatched or short), then 3 reserved bytes.
2. **Read request.** `0x10` with count 1–2 asks for count × 512 bytes; the state goes from 0
   (idle) to 1 (preparing).
3. **Polling.** Status-only sessions with the `0x00` (poll) header follow. After 3 of them,
   the payload is ready.
4. **Ready.** The slave arms the 8 status bytes, with state 2 (ready), and the payload as one
   transaction, and pulls INT low. The host keeps CS low after reading state 2 and clocks the
   payload in the same session. INT goes low in the driver's `post_setup_cb`, just after the
   transaction is armed, so a host can read state 2 a moment before INT falls.
5. **Declining.** A host that deselects after 8 bytes has declined the payload; the slave
   sees a 64-bit transfer and arms the payload again.
6. **Write request.** `0x20` with count 1–2, from idle, takes the state to 3 (receiving). The
   slave arms the 8 status bytes with room for count × 512 bytes as one transaction.
7. **Writing.** The host keeps CS low after reading state 3 and clocks the payload in the
   same session. The slave checks every byte against the pattern and goes back to state 0.
   Status byte 4 then holds the result in every later status: 1 if the full payload matched,
   2 if a byte differed or the payload was short. A host that deselects after 8 bytes has
   declined the write: the slave arms it again, and the result is unchanged.
8. **Between transactions** the slave isn't armed and the host reads 0xFF. With no `A7 F1`,
   it tries again.

The payload is synthetic: byte *i* of a read, and of the write the slave expects, is
`(LBA × 31 + i × 7) & 0xFF`.

`exi-slave-3` added writes (states 3, status byte 4); `exi-slave-2` had reads only, with
status bytes 4–7 reserved.

Protocol v1, in `exi-slave-1` and qemu_esp32 up to `8393f72`, armed the payload as a
separate transaction after the header and signalled readiness only on INT.

## Reports on UART0

Every `exi-slave:` line, the ready line and each read, write, decline or ignored header, goes
to **UART0** (TX GPIO43, 115200 8N1) through ESP-IDF's UART driver. That driver blocks rather
than dropping output. The console, on USB-Serial-JTAG, keeps ESP-IDF's own boot and log
output.

ESP-IDF's USB-Serial-JTAG console drops all output while its SOF-based connection monitor
judges the host gone. It does that on hardware too, and in QEMU it lost a report line in 2 of
21 runs under the AllTheFish P4 harness (Dolphin driving this firmware). A test that counts
reports can't rely on that console. Whatever made the monitor judge the host gone in those
runs was not reproduced in 120 further runs.

Since the change (local, ESP-IDF v6.1.1):
- `check.py` passes at 27 MHz and 1 MHz, with all 17 reports on UART0 and none on USB;
- P4, 40 runs: no report line lost in any. 39 passed; the other crashed in the AllTheFish
  runner's trace polling, a runner bug since fixed (HelaFaye/dolphin `0a7a2d6`).

A side effect: the read turnaround at 27 MHz, under `--icount 2`, fell from about 4000 µs to
about 420 µs of virtual time. The USB console's `printf` had been delaying the loop between
transactions. Earlier turnaround figures include that delay.

`boards.boot` logs UART0 and the USB serial to the node's log, which `check.py` reads, so it is
unchanged.

## Running it

```sh
firmware/exi-slave/build.sh out                       # out/flash.bin (ESP-IDF sourced)
firmware/exi-slave/check.py out/flash.bin run --icount 2
```

`check.py` boots the image with QEMU's `esp32s3.exi-host` (patches 0044 and 0047) on a
socket. Acting as the GameCube, it runs reads under one chip select per session, with the
host's `sel`/`clk`/`desel`: the header, polls until the status says ready, then the payload in
that same session. Every third read first declines the ready payload. It checks:

- every payload byte;
- the status bytes and their sequence numbers;
- exactly 3 polls in the preparing state;
- INT low while the payload is ready (within `INT_ASSERT_NS`, 100 µs, of the status saying
  so), and high again after;
- the firmware's own reports: the full length of every read, and 64 bits for every decline.

Then it runs writes (`--writes`, 6 by default): the request, then the payload in the session
that says receiving. Every third write corrupts byte 100 and must be reported mismatched;
every third first declines and must find the write armed again. It checks the status, its
sequence numbers and the result byte, and the firmware's own reports: matched, mismatched at
byte 100, and 64 bits for every declined write.

It prints each read's turnaround, from the header session's CS high to the status that said
ready, in **virtual time**. That includes the host's waits whenever it caught the slave
between transactions. With `--icount 2` it is instruction-counted (about 4 ns an
instruction). It is not a measurement of a real ESP32-S3: real timing needs a board and a
logic analyzer.

## The EXI host

`-device esp32s3.exi-host,chardev=ID,spi=2,int-pin=14` takes one command per line on its
chardev:

| Command | Answer |
|---|---|
| `xfer HZ HEX` | `ok A HEX t=T`: one CS-framed transfer; A is 1 if the slave was armed |
| `wait NS` | `ok t=T` |
| `int` | `int L` |
| `waitint L NS` | `int L t=T`, or `timeout t=T` |
| `time` | `time T` |
| `sel` | `ok A t=T`: CS low, for a transaction clocked in pieces (patch 0047) |
| `clk HZ HEX` | `ok HEX t=T`: HEX's bytes clocked with CS kept low |
| `desel` | `ok BITS t=T`: CS high; answered after the slave's TRANS_DONE |

T is the virtual time in ns of the answer's event. The master's pins aren't drawn on the logic
analyzer.
