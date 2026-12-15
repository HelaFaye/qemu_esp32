# QEMU project progress

_Last updated: 2026-12-15 (America/Los_Angeles)_

## 2026-12-15 — GP-SPI slave mode and an EXI host (0044); exi-slave firmware

For AllTheFish, the ESP32-S3 is a GameCube Serial Port 2 device: an SPI slave on SP2, with its
microSD card and Wi-Fi behind it. The GP-SPI model was master-only (`CMD.USR` in slave mode
logged "unimplemented"), so no SP2 firmware could run.

### What changed

- **Patch 0044: slave mode in `esp32s3.gpspi`.** It follows ESP-IDF's `spi_slave` driver,
  read at v6.1.1 (`051e4c4`, the HAL and `spi_ll.h`) and run at v5.5.6. The patch row lists its
  behaviour and its assumptions.
  - One finding: v5.5.6 never sets `USER.USR_MOSI`/`USR_MISO` in slave mode (v6.1.1 does).
    The model therefore moves both directions regardless of them; requiring them made every byte
    go missing under v5.5.6.
- **Patch 0044: `esp32s3.exi-host`.** It plays the GameCube side over a chardev. Its answers
  carry the virtual time of their event.
- **`firmware/exi-slave`:** an ESP-IDF app speaking the two-phase framing from AllTheFish's
  handoff: an 8-byte header, INT low when the payload is armed, then the payload. `check.py`
  drives it through the EXI host.
- **CI:** the qtest joins the QEMU workflow's list, and a new `exi-slave` job runs in
  `firmware.yml`.

### Verified (locally, this session)

- `esp32s3-exi-host-test`: 3/3 pass. Every `esp32s3-*` qtest passes: 20 programs, the GP-SPI
  master tests among them. The 44 patches apply from BASE and equal the tree.
- **`exi-slave` with ESP-IDF v5.5.6 under `-icount 2`:** six reads at 27 MHz (512 and 1024 B),
  every byte, the status, INT low then high, and the firmware's full-length reports all correct.
- **Turnaround in virtual time**, from the header's last bit to INT low: 37–59 µs, with
  outliers of 205–226 µs. The firmware's own clock agreed (30–51 µs to arming).
  - These are emulated, instruction-counted numbers, not a chip's.
  - They suggest that a task-based slave misses the handoff's fixed 15–25 µs gap, and that
    waiting on INT is the safer design. Real timing needs a board and an analyzer.

### Not verified

- The model's assumptions:
  - SLAVE1's count for short transfers;
  - what an unarmed slave sends;
  - 0xFF past the TX data;
  - none of the slave's pins drawn on the logic analyzer.
- The slave's output timing at 27–32 MHz. The emulator moves bytes, not edges.
- v6.1.1 run end to end. It is the version AllTheFish pins; only its source was read.

## 2026-12-14 — master and the work branch are one history again

`master` had five commits adding AGENTS.md that `claude/determined-cray-ubv8bw` lacked, and
the work branch had patches 0031-0043 that `master` lacked. Merge `c3b837e` has both; both
branches were fast-forwarded to it (no rewrite). `master` is the canonical branch: it is
Ebiroll/qemu_esp32 `master` (`7605793`, 0 behind) plus all of this fork's work. The two
AGENTS.md versions differed only by the work branch's GPIO/I2SPI section, kept, with its
"branch-specific" wording dropped. Draft #3 (low-speed LEDC outputs) targets `master` and
conflicts; it needs updating by its owner.

Also in this period (merged as #4, `c5bcec1`): patch 0033, `i2spi-chain` takes a full chain
of 240 links (qtest `full-chain`: 240 `icm45686-spi`, each reached alone), and patch 0034,
`SYSTEM_PLL_FREQ_SEL`'s encoding as on the chip (1 = 480 MHz), without which 0032 made
every Arduino-ESP32 3.3 S3 app abort in `setCpuFrequencyMhz()` at boot. SlimeVR's tracker
pins `c5bcec1` and measures with it how many sensors one tracker carries (its
`docs/I2SPI.md` §14.2; emulation results, with `-icount shift=2,sleep=on`).

## 2026-12-14 — Patch 0042: the UART's receive timeout after INT_CLR

Found by gbagate's MMO tests: under CPU load, one server message stayed in a board's UART2 RX
FIFO, in the tunnel stand-in, for 900 s while the other boards got theirs. The sequence: the
RXFIFO_TOUT timer fires and ESP-IDF's handler reads the FIFO; new bytes arrive and re-arm the
timer, which fires again before the handler's INT_CLR; INT_CLR clears that second timeout
too. The bytes stay below the full threshold (120) until more arrive. A probe showed 15 bytes
held, INT_RAW without TOUT, TOUT enabled.

- **Patch 0042**, `esp32.uart`: INT_CLR of RXFIFO_TOUT with `rx_cnt > 0` arms the timeout
  again (`esp32_uart_set_rx_timeout`).
- **`esp32s3-uart-rx-timeout-test`** (new): the sequence above through a socket on UART0.
  Without the fix it fails at the second timeout (line 84); with it, it passes.

Verified locally: the 42 patches apply to BASE 7411393 and build; every QTest in CI's list
passes (22 programs, the new one included). gbagate's own check (every board gets every
server message) is being rebuilt against this patch; its result goes in gbagate's doc/MMO.md.

## 2026-12-14 — The pins' analog side: la-drive (0041) and la/pinsim.py

The emulator's pin edges are ideal; a real analyzer sees a voltage cross its threshold, and
a pin held only by a pull resistor gets there hundreds of ns late. Inspired by how
BetterSPICE models an MCU's GPIO (a source behind an output resistance, pulls, a Schmitt
input), with none of its code (AGPL-3.0 + Commons Clause):

- **Patch 0041**: the GPIO model's `la-drive=on` adds `GPIOn.oe` (driven or not) and
  `GPIOn.pull` (1, 0, z) beside each recorded level. qtest `logic_analyzer_drive`: an
  open-drain pin on its pull-up, driven low, released, driven low again.
- **la/pinsim.py**: each pin between two changes is a Thevenin source charging its
  capacitance; the threshold crossing is closed-form. `la.py sr/compare/fit` apply it when
  the VCD has drive wires (`--board board.json` for the board's values, `--board none` for
  the ideal edges); `la.py`'s default rate is now 12e6, as everywhere else.
- **gpio-validate's capture.py** records with `la-drive`.

### Verified (locally, this session)

- `esp32s3-gpio-test` 7/7, and every `esp32s3-*` qtest passes with 0041; the 41 patches
  apply from BASE and equal the tree.
- `python3 -m pytest la/`: 16 pass (pinsim against closed-form crossings, from the true
  starting voltage; `la.py sr` end to end on a drive-wired VCD).
- `capture.py --icount 2` on gpio-validate: pass 1 found, every channel moves. pinsim moves
  driven edges by about 1 ns and pull-up releases by about 372 ns (I2C on GPIO9/10, and each
  pin as its segment hands it back), so 5 channels now differ from the earlier stand-in
  "real" capture (made from ideal edges) beyond 100 ns; `--board none` matches it.

### Not verified

- pinsim's values (15 pF, 1.4 V threshold, 45 kOhm, 40 Ohm) are estimates. Whether its
  edges or the ideal ones match the HW-747 waits for the real capture.

### Audit of the day's commits, and fixes

- **0041**: `la-pins` and `la-drive` set while a recording ran took effect at once, writing
  values under identifiers its header never declared. They are now taken when a recording
  opens. New qtest `logic_analyzer_settings_mid_recording` fails without it (GPIO6's values
  in a file that declared GPIO5 only) and passes with it; `esp32s3-gpio-test` 8/8.
- **kicad/rfcheck.py**: `eps_eff` took a solder mask with its own `epsilon_r` (10 um) as the
  dielectric under a top-layer trace (eps_eff 3.10 against 2.95 on the fixture's numbers).
  Only core and prepreg layers count now; the test fails without the fix.
- **la.py edges** lists la-drive's wires only with `--all`.
- **0042 (UART), an assumption, labelled here**: the model fires RXFIFO_TOUT again when
  INT_CLR clears it with bytes still in the FIFO. The TRM says only that it comes when
  receiving a byte takes longer than RX_TOUT_THRHD; that the chip fires it again after a
  clear is **not checked against hardware or a document**. It matches what ESP-IDF's driver
  needs to not lose bytes, which real boards don't. To check on a board: hold bytes in
  the FIFO with TOUT enabled and its interrupt off, write INT_CLR, and read INT_RAW after
  the threshold.
- The 0042 entry above says "41 patches" and "22 programs": true when written. Now 43
  patches; still 22 programs (0041 and 0043 add tests to existing ones).
- Commits 1f4ac39 and 6a2702e (another session) are authored as Claude with co-author and
  session trailers, against this repo's rule; they're pushed, so they stay as they are.
  Patch 0042's file is regenerated as HelaFaye (its date and content unchanged).

### CI evidence

All ten jobs green (build-and-test, examples, qemu, gpio-validate, fault-injection,
gbagate, meshcore-bare, t-deck, t-display-s3, wifi-start) on:

- 8c0d9ea, pinsim: [qemu](https://github.com/HelaFaye/qemu_esp32/actions/runs/49282469818),
  gpio-validate capturing with la-drive in the same run;
- 0722239, 0041-0043: [qemu and firmware](https://github.com/HelaFaye/qemu_esp32/actions/runs/49284226064);
- 8cfcacb, the audit fixes: [qemu and firmware](https://github.com/HelaFaye/qemu_esp32/actions/runs/49285944510);
- e8d0ea7, 0042 as HelaFaye: [qemu and firmware](https://github.com/HelaFaye/qemu_esp32/actions/runs/49286341120).

One red run: gbagate on 6a2702e (the other session's merge),
[job](https://github.com/HelaFaye/qemu_esp32/actions/runs/49283202515/job/151632927842). The
devkit's encoder checks failed: "a turn of the encoder changes the screen" and the two after
it. The same model code passed on 8c0d9ea (without 0042), 0722239, 8cfcacb and e8d0ea7. The
check waits by the host's clock: 2 s after boot, then 2 s for the screen to change after a
turn. A slow runner can fall short of that in emulated time, so the check is load-sensitive.
That is not shown to be the cause, and the check is not fixed here.

**Followed up (2026-12-15).** Reproduced locally with the CI failure's three-check signature,
under 12 busy loops on 4 cores. There are two ways to get it, and the CI log can't tell
which one it was:

- **The boot race.** The check turned the encoder before gbagate's shell was up. Its
  "before" frame was the boot screen ("NO INTERFACE"), and the menu coming up passed for
  the turn. Every later step was then one detent off: Diagnostics instead of Settings.
- **A lost detent.** gbagate polls the encoder's pins every 1 ms tick; the model's edges
  came 2 ms apart, and without `-icount` the input task sometimes runs late. Two edges then
  fall between samples, and gbagate counts a glitch instead of a quarter step. The first
  turn check had no retry; `step` already had one. This happened unloaded too: 2 of 3 runs
  lost a detent, which `step`'s retry recovered.

Fixed in `firmware/gbagate/boards_check.py` and `firmware/boards.py`:

- The check waits for `shell started` and a settled screen before its first input.
- The first turn is retried once, only if nothing changed within 10 s, so a slow detent is
  never turned twice.
- After each press it waits for the press's effect, not a fixed 0.5-0.8 s pause; all screen
  waits allow 10 s and end as soon as the screen changes.
- `encoder()` boards send edges 5 ms apart (20 ms a detent, a deliberate turn).

Local runs of the devkit check:

| Version | Unloaded | 4 busy loops | 12 busy loops |
|---|---|---|---|
| Before | 3 of 3 pass, about 18 s | 3 of 3 pass | 0 of 2 |
| After | 3 of 3 pass, about 18 s | 3 of 3 pass, about 19 s | 1 of 2; the turn check passes in both |

Tried and dropped: `-icount shift=2,sleep=on`. It doubled the run time and still failed at
12 busy loops, there on button presses.

CI on fceb0b0: [green](https://github.com/HelaFaye/qemu_esp32/actions/runs/49457026062).
All three boards pass: devkit, supermini and carrier-touch. The full-boards step took 26 s,
as before the change, so every image logs `shell started` and none waits out the 10 s.

### Seams tied

- **The two fading models.** The air hub's per-packet fading (radio/propagation.py) and the
  SDR model's fading over time (0040) are now tested against the same closed-form points:
  Rayleigh P(power < -10 dB) = 0.0952 and Rician K = 10 dB P(< -3 dB) = 0.0999.
  - radio/: within 0.006 over 40,000 draws.
  - Patch 0043 (test only): within 0.05 over 300 seeds. This run gave 0.093 and 0.067;
    over 1200 seeds, 0.097 and 0.102.
  - A Python model of the C formula (16 sinusoids, fd = 0) gives 0.093 and 0.103 over
    200,000 draws, so the 16-term sum is close enough to Gaussian here.
- **kicad/rfcheck.py to la/pinsim.py.** Each trace gets its capacitance from circuitRF's Z0
  and length, with eps_eff from the stackup (Hammerstad). Labelled an estimate: on the
  fixture, Hammerstad's own Z0 is 135 ohm against circuitRF's 130.8.
  - `--pins ... --board-json` writes per-pin `c_trace`; pinsim adds it to `c_pin`.
  - `--board a.json,b.json` merges board files pin by pin.
  - Checked live with circuitRF 1.10.4: the fixture's 4 mm trace is 0.175 pF. Board traces
    are small next to the wire and the analyzer's input.
- **la.py's rate.** Its default is now 12e6, like gpio-validate's capture and docs.
- **Left as it is, by design.** Nothing here reads AllTheFish's `pinout.json`. qemu_esp32
  is the framework, and boards that use it keep their own data. gpio-validate's pin map is
  this repo's, printed on its console.

## 2026-12-09 — From circuitRF: propagation models, an SDR channel, trace analysis

[potatobeanradio/circuitRF](https://github.com/potatobeanradio/circuitRF) (MIT, read at
521fa9ce; its 1.10.4 Linux release run for the trace analysis) supplied three things:

- **radio/propagation.py** (41a2805): free space, log-distance, ITU-R P.1238-13 indoor (with
  Table 5's floor loss) and two-ray models, which refuse outside their sources' ranges, and
  per-packet Rician/Rayleigh fading, selectable in the air hub's environment (`path_loss`,
  `fading`); the default is unchanged. Matches circuitRF's independent reference values to
  1e-9 dB. The P.1238 coefficients are circuitRF's transcription, **not checked against the
  ITU text here**.
- **Patch 0040** (ec1908c): the SDR model's tones and AM bursts take a channel: Rayleigh or
  Rician fading with a Doppler spread (16 sinusoids, seeded, following virtual time) and up
  to four echoes, each turned by its delay at the RF frequency. `esp32s3-sdr-test`: echo
  cancellation/doubling, fading statistics. Next: gbagate's decoder under them (SDR-1a).
- **kicad/rfcheck.py** (c41deca): a board through circuitRF's `impedance` and `review`,
  mapped back to KiCad nets. Optional; refuses boards without a stackup (gbagate's
  GB-BRK-LINK-B has none). Checked live with circuitRF 1.10.4 on its sample board.

Also looked at, not taken: [arwidcool/BetterSPICE](https://github.com/arwidcool/BetterSPICE)
(e686b4e): AGPL-3.0 with the Commons Clause and extra notice terms, so none of its code can
go into QEMU's GPL-2.0 patches or these MIT tools; its MCU part runs its own language, not
compiled firmware, and it has no co-simulation interface for an outside emulator. Usable
as an external tool only (its licence leaves circuits and results to the user).

## 2026-12-08 — UART TX (0035), RMT TX (0036), LEDC (0037), SPI (0038) and I2C (0039) on their pins; GPIO validation firmware

**Branch:** `claude/determined-cray-ubv8bw` (patches 0032, 0035 and `firmware/gpio-validate` from this workstream; 0033 and 0034 from the I2SPI one)

### What changed

- **Patch 0032** (earlier): the S3 cores' CCOUNT follows SYSCLK_CONF/CPU_PER_CONF instead of a fixed 40 MHz. Found by `firmware/gpio-validate`: with `-icount 2` every `esp_rom_delay_us()` took 6x its time. Its PLL_FREQ_SEL encoding was the model's inverted one; **0034** corrected it after it broke Arduino 3.3 boots.
- **Patch 0035**, `esp32s3.uart`: each byte the TX FIFO takes also goes out on U0/U1/U2TXD (GPIO matrix signals 12, 15, 18), bit by bit at the dividers' bit time, in virtual time. TX_DONE and FSM_STATUS.ST_UTX_OUT stay busy until the last stop bit. The chardev path is unchanged. The model's receive-side baud now uses the same dividers (it assumed 40 MHz). GPIO43 (U0TXD after reset) now idles high; `esp32s3-gpio-test` updated for it.
- **Patch 0036**, `esp32s3.rmt`: the TX channels' symbols on RMT_SIG_OUTn (GPIO matrix 81 + n), each level at its time on the channel's own clock, the idle level, TX_STOP. The tick now includes the group clock divider (RMT_SYS_CONF); ESP-IDF's 10 MHz resolution had run 8 times fast. The carrier is not modelled (envelope only, logged).
- **Patch 0037**, `esp32s3.ledc`: a model of the LED PWM controller (it only kept its registers), PWM on LEDC_LS_SIG_OUTn (GPIO matrix 73 + n) with the fraction's dither, updates from the next period, fades and interrupts. `esp32s3-phy-test` no longer checks LEDC as a plain register (LOW_SPEED_UPDATE now reads 0, as on the chip).
- **Patch 0038**, `esp32s3.gpspi`: CS active until TRANS_DONE (it was released at once); SCLK and MOSI drawn bit by bit in the configured mode while the logic analyzer records a pin they reach.
- **Patch 0039**, `esp32s3.i2c`: the transaction's timeline from the timing registers; SCL, SDA and the device's ACKs/data on SDA drawn while recorded; GPIO `sig-low` for a bus device's wired AND. Every peripheral `gpio-validate` exercises now reaches its pins.
- **`firmware/gpio-validate`** prints its pin map at boot (analyzer channel = firmware GPIO); `capture.py --icount` runs `sleep=off`.

### Verified (locally, this session)

- The 35-patch series applies to BASE 7411393 and builds; every S3 qtest passes (intmatrix, gpio, gpspi, spi-devices, i2c, i2c-devices, sx1262, usb-serial-jtag, brownout, phy, lcd-cam, wifi, rmt, mmu, sdr, i2spi, clock, uart-wire) and `esp-periph-test`, `esp-spi-test`.
- `esp32s3-uart-wire-test`: every TXD edge within 1 ns of the expected time for 8N1 at 1 Mbaud, 7E1.5 at 115200 (fractional divider), TXD_INV.
- `gpio-validate` (ESP-IDF 5.5.6) in QEMU, `--icount 2`: GPIO8 decodes to `55 55 48 69` at 115200 (8.68 us bits) and 1 Mbaud (1.00 us); delays 1.19/10.19/100.19/1000.24 us; sync 5.19 us.
- 0036: `esp32s3-rmt-test` (4 cases, the pin to the ns at a 100 ns tick) and every S3 qtest pass; `gpio-validate`'s RMT segment on GPIO7 decodes to `0x123456` (400/800 ns highs, 1.3 us bits).
- 0037: `esp32s3-ledc-test` (4 cases) and every S3 qtest pass; `gpio-validate`'s LEDC segment on GPIO6: 10 kHz 25 % (25/75 us), 100 kHz 50 % (5/5 us), 1 kHz 50 % (500/500 us).
- 0038: `esp32s3-gpspi-test` (8 cases, modes 0 and 3 to the ns) and every S3 qtest pass; `gpio-validate`'s SPI segment: CS 18 us at 1 MHz, `a5 3c` on SCLK/MOSI at 1 and 4 MHz.
- 0039: `esp32s3-i2c-test` (4 cases; the pins decode to `S 90A 00A S 91A 1fA 00N P`, SCL 5000/4975 ns) and every S3 qtest pass; `gpio-validate`'s I2C segment: `a0` NACKed at 100 and 400 kHz. The 39 patches apply to BASE and give the tree tested.
- CI, every workflow passed (QEMU patches, Firmware in QEMU, legacy examples): RMT cddc23d ([48010511383](https://github.com/HelaFaye/qemu_esp32/actions/runs/48010511383), [48010511183](https://github.com/HelaFaye/qemu_esp32/actions/runs/48010511183)); LEDC 9667ad5 ([48011367068](https://github.com/HelaFaye/qemu_esp32/actions/runs/48011367068), [48011367248](https://github.com/HelaFaye/qemu_esp32/actions/runs/48011367248)); SPI da73ad6 ([48012085003](https://github.com/HelaFaye/qemu_esp32/actions/runs/48012085003), [48012084848](https://github.com/HelaFaye/qemu_esp32/actions/runs/48012084848)); I2C b606dd4 ([48012771307](https://github.com/HelaFaye/qemu_esp32/actions/runs/48012771307), [48012771249](https://github.com/HelaFaye/qemu_esp32/actions/runs/48012771249)).
- gbagate devkit gate image (`firmware/gbagate/COMMIT`): its `qemu/accurate_boot.py` passes every check.

### CI evidence (commit 76b199e)

| Workflow | Run | Result |
|---|---:|---|
| Espressif QEMU patches | [47972009267](https://github.com/HelaFaye/qemu_esp32/actions/runs/47972009267) | **Passed** (the 35 patches, every configured qtest including `esp32s3-uart-wire-test`) |
| Firmware in QEMU | [47972009246](https://github.com/HelaFaye/qemu_esp32/actions/runs/47972009246) | **Passed** |
| Legacy ESP-IDF 4.1 examples | [47972009300](https://github.com/HelaFaye/qemu_esp32/actions/runs/47972009300) | **Passed** |

### Not verified

- **No real-board capture yet.** The emulated numbers have not been compared with a SuperMini in PulseView; the 0.19 us `gpio_set_level()` overhead, interrupt latency (~1 us) and the 12 ns toggle burst are emulation-only.
- t-deck, t-display-s3, meshcore-bare and wifi-start were not re-run locally (no PlatformIO here); the Firmware in QEMU run above covers them.
- UART: TX_IDLE_NUM's gap between bytes, RTS/DTR, IrDA and RXD from a pin are not modelled.

### The real-board image

CI's `gpio-validate` job (Firmware in QEMU) builds the image with ESP-IDF v5.5.6 for the
SuperMini HW-747 V0.0.2 (ESP32-S3FH4R2) and uploads it (`gpio-validate-firmware`: the merged
4 MB `flash.bin`, the parts with `flash_args`, `SHA256SUMS`) with the emulated capture
(`gpio-validate-emulated`). Not yet run on the board.

- The first CI build (run 48089174788) was an ESP32 image: `sdkconfig.defaults` was
  git-ignored (`sdkconfig.*`) and never committed. Fixed (now an exception, and `build.sh`
  passes `IDF_TARGET=esp32s3` and refuses any other target, flash size, console or CPU
  speed). Its emulated capture had raced the console; `capture.py` now records from boot
  and fails unless pass 1 has its 9 syncs and every channel moves.
- The image is reproducible (`CONFIG_APP_REPRODUCIBLE_BUILD`, a fixed `version.txt`): run
  [48093627702](https://github.com/HelaFaye/qemu_esp32/actions/runs/48093627702) at edce32f
  printed the same SHA-256 for every file as a local build of that commit
  (`flash.bin` b1be55f8...). This session can't download Actions artifacts (their blob host
  is outside its network policy), so the image handed over was that matching local build.

### Comparison tooling (rehearsed, 2026-12-09)

`la/` was rehearsed with a stand-in for a board capture (the emulated recording from boot:
the start-up pulse, two passes, 50 ppm slower, sampled at 24 MHz). Fixed: the `.sr` writer
kept the wrong level when a pin changed more than once within a sample (the `emulated.sr`
handed out had GPIO3 high after its burst; a corrected one was given); `compare`/`fit`
couldn't align captures with more than one pass or a start-up pulse. They now pick sync
pulses by width, use the last whole pass, work per segment, sample the emulated side at the
real rate, mark sub-sample pulses `unresolved` and give slopes' uncertainty; the stand-in
matches and its 50 ppm is found (-53 +- 2 ppm). `la/`'s tests now run in CI (Espressif QEMU
patches). The capture instructions said "at least 30 ms": a capture must be 1.1 s or more
(2 s advised) to hold a whole pass wherever it starts.

### Next

1. Real SuperMini capture of `gpio-validate` (PulseView, 24 MHz, D0 rising), then `la/la.py compare` and `fit` against the emulated one.
2. What the pins still lack: the RMT carrier, SPI MISO and quad lines, receive sides (UART RXD, RMT RX) from a pin, I2C clock stretching, UART TX_IDLE_NUM (plan section 4), each with a VCD qtest like `esp32s3-uart-wire-test`.

## 2026-11-30 — Fan-array I2SPI READY selector model

**Branch:** `claude/determined-cray-ubv8bw`  
**Commit:** `dcb8ace2f4d570879ee8cf1c91d59affb2797a5c`

Added patch 0031, `i2spi-chain: model fan-hub READY input and selector status`.

- `i2spi-chain` accepts `fan-hubs=1/2` to identify locally powered hub nodes.
- Each node has a named `ready` GPIO input, indexed by I2SPI node id. The S3-side pin drives this modeled line; the selector identity response samples its current level.
- Fan-hub selector identity status advertises `SPI_READY_SUPPORTED` (bit 5) and reports the live `SPI_TRANSACTION_READY` level (bit 4).
- Fan-hub nodes do not react to generic `POWER_ALL`, `SET_SENSOR_POWER` or `SET_SENSOR_RESET` as if they had a remote sensor rail.
- The QTest checks pull-down/not-ready, live high/low transitions on successive identity reads, capability reporting, legacy power-command isolation, selector reset behavior and chip-select selection without a sensor-power command.

### CI evidence

| Workflow | Run | Result |
|---|---:|---|
| Espressif QEMU patches | [#71](https://github.com/HelaFaye/qemu_esp32/actions/runs/46562859665) | **Passed** — patch series built and all configured QTests passed |
| Firmware in QEMU | [#95](https://github.com/HelaFaye/qemu_esp32/actions/runs/46562859654) | **Passed** — existing firmware-in-QEMU suite built and booted |
| Legacy ESP-IDF 4.1 examples | [#122](https://github.com/HelaFaye/qemu_esp32/actions/runs/46562859627) | **Passed** |

The QEMU patch CI includes the new `esp32s3-i2spi-test/fan-hub-ready` test. The Firmware-in-QEMU workflow is regression coverage of existing board firmware; it does not yet run the fan-array firmware or prove its SPI-slave transport.

### Verification boundary

This milestone is **selector-interface emulation**, not a complete fan-hub emulator. The ICM-45686 SPI model is a stand-in selected device used to check the hardware CS-gate path. The new qtest manually drives the READY input; it does not derive READY from an ESP-IDF transaction queue.

Not yet modeled or verified:

- ESP32-S3 SPI-slave transaction descriptor queue and completion semantics.
- The full two-phase 64-byte request / separate zero-filled response-poll exchange.
- Fan-hub codec and endpoint request dispatch, duplicate/stale sequence handling, finite lease expiry and telemetry.
- Core 0 transport-to-Core 1 mailbox behavior.
- Physical selector input threshold, pull-down sizing, reset/power sequencing or S3 GPIO selection.

### Next

1. Model the S3 SPI-slave as a one-slot transaction endpoint and connect queue acceptance/completion to the selector READY GPIO.
2. Add qtests for request reception, READY-low completion, response preparation/queueing, response poll, re-arm, malformed frames and no pipelining.
3. Connect the portable fan-hub endpoint/lease behavior to the model and test sequence idempotency and expiry.
4. Keep hardware timing and electrical claims separate; QEMU behavior is not a substitute for bench validation.

No physical I2SPI fan-hub selector or ESP32-S3 SPI-slave transport has been validated by this milestone.
