# Testing

Three layers, from the registers up.

## Device tests (qtests)

Each patch comes with QEMU qtests that drive its devices the way their drivers do:
register by register, checking pins, buses, interrupts and timing. They live in the
patched tree, `tests/qtest/`:

| Test | Covers |
|---|---|
| `esp32s3-intmatrix-test` | The interrupt matrix's status registers |
| `esp32s3-gpio-test` | GPIO pads, IO_MUX pulls and interrupts; logic analyzer (with `la-drive`'s drive and pull wires). Patch 0049 adds 256 GPIO-matrix peripheral `sig-in` inputs; qtests for fan-out, inversion, constants, `FUN_IE` gating and reserved pads passed in [50529153897](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153897), including `/xtensa/esp32s3/gpio/peripheral_input_matrix`. Companion firmware/legacy checks on the latest PR head remain active. Direct IO_MUX bypass and APB input synchronization remain unmodeled. |
| `esp32s3-gpspi-test` | GP-SPI2/3: chip selects, phases, timing, GDMA; the pins from the analyzer's VCD in modes 0 and 3 (CS until TRANS_DONE, every SCLK edge and MOSI bit at 10 MHz) |
| `esp32s3-exi-host-test` | GP-SPI2 slave mode under a test-side EXI host: full-duplex W0–W15 and GDMA transfers, the advertised 8192-byte maximum by `xfer` and `clk`, refusals of one byte more and of an over-long line (0050), linked TX/RX descriptor chains across buffer boundaries with partial final RX writeback (0048), `SOFT_RESET` cancelling a pending completion and re-arming (0048), CS-framed completion, a transaction clocked in pieces under one chip select (`sel`/`clk`/`desel`: TRANS_DONE only at deselect, bytes in order, short and unarmed sessions), `SLAVE1.DATA_BITLEN` (short, complete and over-length GDMA transfers), `TRANS_DONE`, `CMD.USR`, unarmed-slave behavior, INT transitions and wait timeout. Does not emulate GameCube EXI channel arbitration or DMA. |
| `esp32s3-mwdt-test` | Timer-group watchdog (TIMG0) without `CONF_UPDATE_EN`, which ESP32-S3 lacks: stage 0's interrupt after its hold, a hold written after the enable, a feed restarting the stage, a write-protected configuration not applied |
| `esp32s3-spi-devices-test` | ILI9341, XPT2046, SD; a display's power domain; noise on its wires |
| `esp32s3-i2c-test` | I2C0/1: transfers, NACKs, long writes; the pins from the analyzer's VCD with a TMP105 (START, address, ACKs, repeated START, its bytes, NACK, STOP; SCL low and high to the ns) |
| `esp32s3-i2c-devices-test` | SSD1306, touch, keyboard, MCP23017, buttons and encoders, the ICM-45686 IMU's FIFO and motion; power domains; bus noise; pin glitches |
| `esp32s3-sx1262-test` | Two QEMUs' radios on one air |
| `esp32s3-usb-serial-jtag-test` | USB Serial/JTAG with and without a host; IN_EMPTY while the FIFO is empty |
| `esp32s3-brownout-test` | The supply, the brown-out detector, power cuts |
| `esp32s3-phy-test` | What Wi-Fi start-up polls (calibrations, the MAC's reset), the temperature sensor, ADC conversions |
| `esp32s3-wifi-test` | The Wi-Fi MAC and access point: a beacon received, the receive registers ESP-IDF follows, a reload, a probe answered, nothing off channel; malformed input: transmit lengths from 0 to 4095, an SSID element too long for its frame, a frame larger than the guest's buffer, short data frames |
| `esp32s3-rmt-test` | The RMT's transmit side: an LED's three bytes sent and read back, the threshold and end interrupts on a wrapping transmission; the pin from the analyzer's VCD at a 100 ns tick (each level at its time, equal levels with no edge, an end marker's level, the idle level) and TX_STOP part-way |
| `esp32s3-mmu-test` | One flash page at two virtual pages: unmapping one leaves the other readable |
| `esp32s3-sdr-test` | The dump engine: tuning by the analog I2C master and the hop register, a tone at each rate (its level, its offset, not its image), noise and the gain field, which bank and lanes a capture writes, an AM/Manchester burst read back bit by bit; echoes (cancelling, doubling, halving) and fading (Rician, a fixed Rayleigh draw and its seed, Doppler-spread mean power, and its distribution over 300 seeds against the closed form the air hub's fading is checked against too) |
| `esp32s3-i2spi-test` | An I2SPI chain and ICM-45686s: identity reads, sensor power, one-hot arming, the strobe and software chip selects, malformed frames, an empty cable, a mis-flashed node, a two-select fight seen; fan-hub READY capability and live pin transitions; locally powered hub selection without sensor-power commands; the FIFO's packets; a full chain of 240 ICM-45686s, each reached alone |
| `esp32s3-clock-test` | The cores' clock (CCOUNT's rate): each SYSCLK_CONF/CPU_PER_CONF selection on the SoC's clock and both cores' clk-in, and a reset back to 80 MHz |
| `esp32s3-uart-wire-test` | UART1's TXD on a pin, from the analyzer's VCD: 8N1 at 1 Mbaud back to back, 7E1.5 at 115200 from a fractional divider with the format and rate changed while it sends, TXD_INV; every edge within 1 ns; TX_DONE and FSM_STATUS busy until the last stop bit |
| `esp32s3-uart-rx-timeout-test` | UART0's receive timeout from a socket on its serial line: it comes when the line goes idle with bytes in the FIFO, and comes again when INT_CLR clears it while bytes still wait (bytes that arrived as the handler drained the FIFO); it stays away once the FIFO is empty |
| `esp32s3-ledc-test` | LEDC PWM on a pin from the analyzer's VCD: edges at their exact times, the duty fraction's dither, an update from the next period and a fade with its end interrupt, the overflow interrupt, the idle level and timer reset, the timer's count |
| `esp32s3-lcd-cam-test` | LCD_CAM: an ST7789 on its parallel bus, commands and pixels by GDMA, byte order, the done interrupt; the glass read back exactly |

```sh
cd ~/esp-qemu/build
for t in esp32s3-intmatrix-test esp32s3-gpio-test esp32s3-gpspi-test esp32s3-spi-devices-test \
         esp32s3-i2c-test esp32s3-i2c-devices-test esp32s3-sx1262-test \
         esp32s3-usb-serial-jtag-test esp32s3-brownout-test esp32s3-phy-test \
         esp32s3-lcd-cam-test esp32s3-wifi-test esp32s3-rmt-test esp32s3-mmu-test esp32s3-sdr-test \
         esp32s3-i2spi-test esp32s3-clock-test esp32s3-uart-wire-test esp32s3-ledc-test \
         esp32s3-uart-rx-timeout-test esp32s3-exi-host-test esp32s3-mwdt-test; do
  ninja tests/qtest/$t && QTEST_QEMU_BINARY=./qemu-system-xtensa ./tests/qtest/$t
done
```

The device models also run clean under AddressSanitizer and UBSan: configure a second build
with `--enable-asan --enable-ubsan` and run the same tests with
`ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1`. Do this
for a change to anything that parses what the guest or the network gives it.

Last run 2026-12-24, on the series through 0050 plus 0051, with GCC's ASan and UBSan:
- all 24 suites in `espressif-qemu.yml` ran;
- there were no AddressSanitizer or UndefinedBehaviorSanitizer reports, the log of every suite
  searched;
- the first pass had two test failures in `esp32s3-exi-host-test`, both synchronisation that
  relied on host time and both fixed by 0051. The suite then passed 5 runs of 5.

The run is manual, not a CI job.

The Python tools have their own: `python3 -m pytest radio/ faults/ kicad/ la/`.

## Real firmware as test cases

Each emulated feature is confirmed by real firmware, built from its own repository at a
pinned commit and checked on its board by what it does: what it prints, what's on its
screen, what it sends. A failure means the emulation is wrong or missing something, and
the check says where. These projects aren't maintained here; they were picked for the
peripherals they use. Details and how to run each: [`firmware/`](../firmware/README.md).

| Firmware | Board | What it confirms |
|---|---|---|
| [gbagate](https://github.com/HelaFaye/gbagate) | its touch carrier, devkit and Supermini | ILI9341, XPT2046, SD over SPI with ESP-IDF's sdspi, MCP23017s (a chip reader, and buttons), ST7735, GPIO buttons, its encoder; the picture read back from the glass, touches, turns and button presses reaching the UI; on the devkit, Settings switching it from the encoder to its switches |
| [meshcore-bare-esp32s3](https://github.com/mytechnotalent/meshcore-bare-esp32s3) | ESP32-S3 + SX1262 | GP-SPI2, GPIO interrupts, the SX1262 and time on air, the air hub; NimBLE over virtual Bluetooth with a phone pairing. Two nodes advertise over LoRa and store each other as contacts; a phone reconnects and pairs 30 times while the node sends a queued notification (`stress_hci.py`), and `build.sh` checks the image's HCI transport lock (`bluetooth/nimble_hci_uart_lock/check.py`) |
| [LilyGO T-Deck](https://github.com/Xinyuan-LilyGO/T-Deck) (factory firmware) | T-Deck | The ST7789 under TFT_eSPI and LVGL, the GT911 and keyboard, RadioLib on the SX1262, PSRAM, USB Serial/JTAG, its peripherals' power switch, Wi-Fi start-up; its main loop: keys typed reach it, its radio sends, its screen answers |
| [LilyGO T-Display-S3](https://github.com/Xinyuan-LilyGO/T-Display-S3) (factory firmware) | T-Display-S3 | LCD_CAM and the GDMA under ESP-IDF's esp_lcd i80 driver, LVGL, octal PSRAM, LEDC, Wi-Fi start-up; its UI on the glass, its KEY button turning its pages |
| [spi-slave-contract](../firmware/spi-slave-contract) (a minimal ESP-IDF app) | SuperMini | ESP-IDF's spi_slave driver contract on GP-SPI2's slave mode (0044) through the EXI host: CS framing, readiness and early transfers, `trans_len` against the descriptor, DMA buffer rules, descriptor ownership and dropped unretrieved results, the ISR's core and blocked interrupts, callbacks in interrupt context, a turnaround distribution; what the silicon must decide (short and overlong `trans_len`, past a 6-byte rx buffer) recorded, not asserted |
| [wifi-start](../firmware/wifi-start) (a minimal ESP-IDF app) | DevKitC | Wi-Fi: start-up (the PHY's calibrations, the MAC's reset), then with an access point a scan, a connection, DHCP and a UDP round trip with the host |
| [SlimeVR tracker](https://github.com/HelaFaye/SlimeVR-Tracker-ESP) | SuperMini; ICM-45686s on I2C, or on SPI behind I2SPI chains | Tested in its own repository, which clones this one (`qemu/` there): it boots, finds its IMUs, joins Wi-Fi and streams rotations that follow the IMUs to a stand-in server; and its sensors on I2SPI chains in nine configurations and faults |

What the test cases have found, so far (each fixed, with a qtest that reproduces it):
- QEMU's SD model in SPI mode answered CMD9/CMD10 only from the wrong state and CMD13
  with the SD bus's response (patch 0008), and carried an illegal command's error into
  the next command's R1 (0013): gbagate's card wouldn't mount.
- The GT911 dropped INT before the host had read the touch (0009): the T-Deck's touch.
- The S3's PHY calibration waited forever on a peak detector (0009), then on a TX
  DC-offset measurement, the temperature sensor, IQ estimation and the MAC's reset
  (0015): Wi-Fi start-up, and the T-Deck's whole main loop behind it; then on an ADC
  conversion (its battery reading, 0015).
- The T-Display-S3 panicked dividing by LEDC's clock divider, which read 0 (0018); then
  its screenshots came out sheared: QEMU's `screendump` padded each row of a 170-pixel
  screen (0016). The panel had it right all along.
- With frames moving, ESP-IDF 5.4's receive path followed descriptor registers the
  ported MAC left at 0, and panicked; the access point only reached one fixed station
  MAC, and the chip's was 00:00:00:00:00:00 (0019).
- The SlimeVR tracker found four gaps, each fixed here with a qtest where one can show it:
  - Every Arduino-ESP32 3.x sketch that sized or hashed itself (`ESP.getSketchSize()`,
    `getSketchMD5()`, OTA) jumped to 0xdeadbeef. Unmapping esp_image_verify()'s second
    view of the running app's flash cleared the page both views shared (0021).
  - Writing an RGB_BUILTIN LED hung `setup()`: the RMT was unimplemented, so its
    transmissions never ended (0022).
  - Discovery by broadcast learned 127.0.0.1 as the server: libslirp's reply to a
    broadcast carries the host's loopback address (0023).
  - With IMUs, it gave both up at once: the ICM-45686 model's FIFO started filling at the
    first read, not at power-up, so that read found nothing after the sensor timeout had
    passed. Then turns came out 16 times too fast: the model applied the 20-bit values'
    sensitivities to their top 16 bits (0027).

  It also found three bugs in the tracker itself, fixed there: a boot loop from linking
  the legacy I2C driver beside Arduino 3.x's Wire, a background I2C scan that never
  worked, and built-in Wi-Fi credentials that were never tried.
- With its IMUs on I2SPI chains (0030), the tracker found a bug of its own: a chain with
  no strobe conductor (software chip selects) never told its nodes to leave strobe mode,
  so the nodes dropped every SET_CS and every sensor on the chain read as absent. Fixed
  in the tracker, with a scenario in its host simulation, which had never run a chain
  without a strobe.
- Encoder edges came faster than firmware polling each tick could follow (0014):
  gbagate's devkit encoder.
- In gbagate itself, its own QEMU checks found an ST7735 driver sending pixels low byte
  first, and no board mounting its SD card. On the devkit, the first change of Settings >
  input isn't applied (`pio/src/gate_app.c` fills `applied_input` in after the edit has
  stored the new mode): the UI asks for the five-way's keys while the hardware reads only
  the encoder, so the board can't leave Settings and the change is never saved. Reported
  to gbagate; `boards_check.py` notes it and goes on with a second change, which applies.

And the stress demos, each against a small target firmware of its own
([`faults/`](../faults/README.md)): a glitch campaign on a PIN check, power cuts during
NVS writes, ESP-IDF's I2C driver through bus noise.

## Testing your own firmware

A firmware repository that wants these tests keeps them itself, beside its code, and
carries qemu_esp32 as a clone: a git submodule (`git submodule add
https://github.com/HelaFaye/qemu_esp32 qemu_esp32`) or a pinned clone its CI checks out.
Its checks import `qemu_esp32/firmware/boards.py` and use `patches/espressif-qemu/build.sh`
for the patched QEMU. A contributor who has a qemu_esp32 checkout of their own (to try a
QEMU change against the firmware) can replace the clone with a symlink to it, locally:

```sh
rm -rf qemu_esp32 && ln -s ~/src/qemu_esp32 qemu_esp32
git update-index --skip-worktree qemu_esp32    # never stage or push the symlink
```

and undo it with `git update-index --no-skip-worktree qemu_esp32` and a fresh
`git submodule update`. The test cases under `firmware/` here are for firmware this
repository doesn't own, or its own minimal apps (`wifi-start`).

## CI

| Workflow | Runs |
|---|---|
| `.github/workflows/espressif-qemu.yml` | Builds the patched QEMU, runs the qtests above and Espressif's own, and the Python tests |
| `.github/workflows/firmware.yml` | Builds QEMU once, then each test case's firmware from its repository, and checks it on its board; the fault, power and bus demos; boards from KiCad |
| `.github/workflows/main.yml` | Ebiroll's original build of `examples/` (upstream; failing, not maintained here) |

Logs, screenshots and campaign results are uploaded as artifacts of each run.
