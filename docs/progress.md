## 2026-12-19 — GPIO matrix peripheral input routing (patch 0046)

PR #8 is a **draft stacked follow-up** on [qemu_esp32 PR #7](https://github.com/HelaFaye/qemu_esp32/pull/7),
which is itself stacked on PR #6. Branch: `feat/esp32s3-gpio-matrix-peripheral-inputs`.
Code patch commit: `4e1e37b03f876f1c931520c2fb71f415da90cc55`; latest documentation head:
`8af3a0083825f3c2ee95af91116dc05f680d3c8f`; base PR #7 head:
`961b87a2aef4af36e889a736dbf95d5b27f541de`. PRs #6 and #7 remain open, non-draft and
mergeable. No PR has been merged and the AllTheFish downstream emulator pin is unchanged.

Patch 0046 exposes 256 named `sig-in` outputs for ESP32-S3 `GPIO_FUNCy_IN_SEL_CFG`.
It resolves `FUNC_SEL[5:0]`, `SIG_IN_INV[6]`, `SIG_IN_SEL[7]`, matrix pads GPIO0–21 and
GPIO26–48, constant high `0x38`, constant low `0x3c`, inversion and IO_MUX `FUN_IE`
gating. The output is combinational; direct IO_MUX bypass and APB synchronizer/filter timing
remain out of scope.

The new qtest covers one-pad fan-out, input transitions, inversion, constants, `FUN_IE`
disable/re-enable, GPIO48, unbonded GPIO22 and reserved selector values.

**Patch application / validation history (preserve all attempts):**
- Early attempts [50518588690](https://github.com/HelaFaye/qemu_esp32/actions/runs/50518588690),
  [50519386480](https://github.com/HelaFaye/qemu_esp32/actions/runs/50519386480),
  [50519410370](https://github.com/HelaFaye/qemu_esp32/actions/runs/50519410370),
  [50520469484](https://github.com/HelaFaye/qemu_esp32/actions/runs/50520469484) and later
  revisions failed at `git am` before QEMU compilation. The Python suite passed 89 tests with
  2 skipped in 50520469484; that did not validate the C patch.
- Root cause was cumulative patch-series context: the GPIO sources had also been modified by
  0035 and 0039 in addition to 0001, 0002, 0029, 0038 and 0041. The patch runner now prints the
  failed patch name, post-previous-patches GPIO sources, escaped whitespace and exact `.rej` hunks.
- The corrected source-context patch is code commit
  `4e1e37b03f876f1c931520c2fb71f415da90cc55`.
- Code-head patch/build/QTest workflow
  [50529153897](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153897) **passed**.
  Patch 0046 applied; QEMU compiled; `esp32s3-gpio-test` compiled and linked; new test
  `ok 9 /xtensa/esp32s3/gpio/peripheral_input_matrix`; all five EXI-host tests passed
  (buffer, single-descriptor DMA, chained descriptors, pending-reset/re-arm, wait/INT).
  Reset reply in this run: `ok 1 11 t=9001`.
- The same patch/build/QTest workflow on documentation heads
  [50529397605](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529397605) and the
  later branch head are part of the current PR head validation chain; 50529397605 completed green.
- Legacy ESP-IDF 4.1 run [50529393561](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529393561)
  passed on head `d6479179`.
- Firmware in QEMU on code head `4e1e37b`, run
  [50529153900](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153900), had the QEMU,
  EXI-slave, T-Display-S3, Wi-Fi-start, T-Deck, MeshCore-bare and GPIO-validation jobs passed;
  `gbagate` and `fault-injection` were in progress at last poll.
- On current PR/doc head `8af3a0083825f3c2ee95af91116dc05f680d3c8f`, fresh checks are active:
  [patch/build/QTests 50530053134](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530053134),
  [Espressif build/test 50530045660](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045660),
  [firmware in QEMU 50530045680](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045680),
  and [legacy ESP-IDF 4.1 50530046066](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530046066).
  Do not cancel these jobs; this is the current-head validation.
- PR #8 stays a draft until these current-head companion checks finish and the results are reviewed.

**Known limits:** patch 0046 models combinational GPIO-matrix input levels only. It does not
implement APB sampling/synchronizer delays, direct IO_MUX peripheral input paths, a GP-SPI slave
bit/edge state machine, or slave-side SCLK/MOSI/MISO/CS waveforms. The test-side EXI host remains
a byte-framed GP-SPI master, not a GameCube EXI controller. No silicon timing or board-level
qualification is implied.

The AllTheFish downstream pin remains `4ebff77b4e4cc0c4a48f1fdd8ae4b034028569f8`. Integration
order remains PR #6 first; retarget/revalidate PR #7 on master and merge it; then retarget/revalidate
PR #8. Do not change the downstream pin before PR #6's exact merged master SHA passes the AllTheFish
ESP-IDF v6.1.1 fixture.

## 2026-12-19 — GP-SPI slave reset and chained-DMA qtests (patch 0045)

A follow-up is stacked on qemu_esp32 PR #6, using branch
`test/esp32s3-gpspi-reset-gdma-chains` based on PR #6 head
`3a6d59fecc08c2dccb43605c591b084c81f8aa09`. It does not change PR #6 or the AllTheFish
emulator pins.

Patch 0045 extends `esp32s3-exi-host-test` with two regression cases:

- Two linked TX descriptors (3 + 5 bytes) and two linked RX descriptors (5 + 11 byte
  capacities) transfer an 8-byte frame across both boundaries. The last RX descriptor is
  intentionally partial; the test checks copied bytes, untouched tail sentinel bytes,
  descriptor lengths, owner clear and EOF writeback.
- A one-byte transfer at 1 MHz is started, then `SOFT_RESET` is applied before the GP-SPI
  completion deadline. The test verifies no stale `TRANS_DONE` appears after that deadline,
  then re-arms the controller and verifies a fresh transfer completes.

The pending-reset case cancels the **GP-SPI completion timer**; the independent test-host
timer still completes the virtual CS interval and returns the byte. It is not a physical
mid-byte CS-abort test. The descriptor test exercises the Espressif QEMU GDMA linked-list
implementation at the pinned base in `patches/espressif-qemu/BASE`, not physical DMA
prefetch or cache-coherency behavior.

The first QEMU PR #7 run [50514441894](https://github.com/HelaFaye/qemu_esp32/actions/runs/50514441894)
built the 45-patch tree successfully. Host tools and the buffer, single-descriptor GDMA, and
chained-descriptor qtests passed; the pending-reset test failed its reply-prefix assertion.
The log did not include the host reply. Patch 0045 was amended at
`df521db2d9de53eccdba7be76a42138a3cb87ecd` to give QEMU a 50-microsecond host scheduling
window to consume the chardev command before virtual time advances, and to print the actual
reply if it fails again.

The amended-head retry [50516495342](https://github.com/HelaFaye/qemu_esp32/actions/runs/50516495342)
passed the full patch workflow: host tools, QEMU build, and all configured qtests. In
`esp32s3-exi-host-test`, all five cases passed: buffer, single-descriptor DMA, chained
descriptors, pending-reset/re-arm, and wait/INT. The reset test's diagnostic was
`ok 1 11 t=8001`; it then verified that the cancelled completion did not later raise
`TRANS_DONE` and that a fresh transfer completed after re-arm. The chardev scheduling window
is therefore retained. This proves the virtual-model timer/state contract under qtest, not
physical mid-byte CS abort or silicon timing.

PR #7 is now ready for review, still stacked on PR #6. Merge PR #6 first; then retarget PR #7
to `master` and rerun the full workflow against the resulting base.

PR #6's previously green CI remains independent and unchanged. The AllTheFish KiCad job now
passes with 223 stock symbol libraries, 155 stock footprint libraries, all 4 referenced symbol
and 10 footprint nicknames resolved, matching 33 nets/143 pins, and a fresh A3 schematic PDF/SVG.
Its report has 0 errors and 2 warnings, both `lib_symbol_mismatch` for Y1
(`Device:Crystal_GND24`) and J2 (`Connector:Micro_SD_Card`); these symbol-copy differences
still need comparison against the pinned KiCad 9.0.9 libraries before disposition. Artifact
[17320612997](https://github.com/HelaFaye/AllTheFish/actions/runs/50514586664/artifacts/17320612997).
The corrected-head AllTheFish platform run and earlier runtime-only jobs remain pending at this
checkpoint. Do not update `firmware/sp2-exi/qemu_esp32.commit` until PR #6 is merged and its
exact merge SHA passes the downstream fixture.

## 2026-12-19 — GP-SPI slave mode and test-side EXI host (patch 0044)

Patch 0044 adds ESP32-S3 GP-SPI2/3 slave mode following the ESP-IDF `spi_slave` driver
(v5.5 and v6.1) and a QEMU-side `esp32s3.exi-host` device for deterministic host-driven
tests. The host clocks GP-SPI transfers over a chardev and observes the ESP32-S3 GPIO INT
level in virtual time. It is a **test-side GP-SPI master**, not a GameCube EXI-controller
model: it does not emulate EXI channel arbitration, channel/device selection, EXI DMA or a
physical console bus. The real SP2 connector is addressed by Swiss as EXI channel 2/device 0;
that address is not an input to this QEMU fixture.

The patch also adds `firmware/exi-slave`, an ESP-IDF synthetic two-phase test app: an 8-byte
header/status exchange, a ready/INT transition, and a patterned 512/1024-byte payload. It is
not production firmware and does not exercise SDMMC, FAT, Wi-Fi/BBA or a frozen storage
protocol.

### Verification

- QEMU patch workflow [49673778703](https://github.com/HelaFaye/qemu_esp32/actions/runs/49673778703)
  passed on the initial feature branch, including patch application, QEMU build and configured
  qtests including `esp32s3-exi-host-test`.
- Firmware workflow [49673778545](https://github.com/HelaFaye/qemu_esp32/actions/runs/49673778545)
  passed the dedicated `exi-slave` job. The overall workflow was red because the unrelated
  `meshcore-bare` job failed; other jobs, including `exi-slave`, completed successfully.
- Downstream AllTheFish platform workflow
  [50470759132](https://github.com/HelaFaye/AllTheFish/actions/runs/50470759132) passed on
  the exact pinned QEMU revision `4ebff77b4e4cc0c4a48f1fdd8ae4b034028569f8`, with ESP-IDF
  v6.1.1: 24 synthetic two-phase reads at 27 MHz and 24 at 1 MHz, validating sequence/state,
  alternating payload sizes, ready-line transitions and full descriptor-length reports.

### Known model boundaries

The model's unarmed-slave response and 0xFF fill beyond TX data are explicit assumptions, not
claims derived from the ESP32-S3 TRM. QEMU models transfer results and virtual event times, not
the physical slave's EXI/MISO edge timing. The EXI host's GPIO observation does not model the
GameCube's own input threshold/pull behavior. No physical 27–32 MHz timing, power, RF, connector
or GameCube/Swiss compatibility is established.

# QEMU project progress

_Last updated: 2026-12-14 (America/Los_Angeles)_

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
