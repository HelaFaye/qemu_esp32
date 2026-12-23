# exi-slave — a GameCube Serial Port 2 slave on the emulated ESP32-S3

A minimal ESP-IDF app for testing an SP2 (EXI channel 2, device 0) device's SPI slave path in
the emulator. The `esp32s3.exi-host` QEMU device is only a test-side GP-SPI master: it does
not emulate the GameCube EXI controller, EXI DMA, or channel arbitration. The real SP2 address
is channel 2, device 0. It is the transport half of AllTheFish's unified-slave architecture: no SD card,
no Wi-Fi.

- **SPI2** is an ESP-IDF `spi_slave` on its IO_MUX pins: CS GPIO10, SCLK GPIO12, data in
  GPIO11, data out GPIO13. It runs in mode 0 with DMA.
- **INT** is GPIO14, open drain with the internal pull-up, active low.

## The two-phase protocol

1. **Phase A.** The host clocks an 8-byte header: opcode, count, LBA (big-endian) and 2 pad
   bytes. It reads back a status: `A7 F1`, a sequence number, the state.
2. **Turnaround.** For `0x10` (read), the slave fills count × 512 bytes, arms them, and pulls INT
   low from the driver's `post_setup_cb`, once the transfer is armed.
3. **Phase B.** The host clocks the payload out. The slave releases INT and arms phase A again.

The payload is synthetic: byte *i* is `(LBA × 31 + i × 7) & 0xFF`.

## Running it

```sh
firmware/exi-slave/build.sh out                       # out/flash.bin (ESP-IDF sourced)
firmware/exi-slave/check.py out/flash.bin run --icount 2
```

`check.py` boots the image with QEMU's `esp32s3.exi-host` (patch 0044) on a socket. Acting as
the GameCube, it runs six reads at 27 MHz and checks:

- every payload byte;
- the status bytes;
- INT going low, then high again;
- the firmware's own report of each transfer's length.

It prints each read's turnaround, from the header's last bit to INT low, in **virtual time**.
With `--icount 2` that is instruction-counted (about 4 ns an instruction). It is not a
measurement of a real ESP32-S3: real timing needs a board and a logic analyzer.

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
