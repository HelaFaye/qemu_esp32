## 2026-12-30 (later) — emsim.py's low-frequency floor found and fixed; the SP2 numbers corrected

The first SP2 solve (entry below) had CLK<-CS coupling flat near -50 dB from 10 to 100
MHz, where coupling with no DC path falls 20 dB/decade. Two causes, each tested in
isolation:

- **Stopping at -25 dB.** The board rings slowly; a -25 dB stop (3.6 ns of record) cut
  that ringing off and raised the coupling 5-7 dB below 50 MHz. Stops at -50 dB
  (9.4 ns) and -75 dB (24.4 ns; 600 k step limit, -68 dB reached) agree within 0.6 dB
  at every reported frequency.
- **Substrate loss as a constant conductivity** (tan delta at fmax / 2). That is a DC
  leakage path between nets on opposite faces. Below tan delta x fmax / 2 (40 MHz here)
  it outweighs the capacitive coupling between CLK's F.Cu and CS's B.Cu contacts: about
  10 dB at 10 MHz. Above 100 MHz lossless and lossy agree within 0.4 dB, and the
  through loss at 2 GHz moves 0.06 dB.
- **Ruled out.** The excitation (a pulse rich down to DC changed nothing on two-trace
  test boards, within 1.4 dB) and the ground copper (SP2's reference is one connected
  piece across both layers).

`emsim.py` now defaults to `--end-db -50`, `--max-steps 600000` and `--dielectric-loss
none`; `--dielectric-loss conductivity` keeps the old model. Both settings are recorded
in each result.

**SP2 re-solved with the defaults** (CLK and CS only, `--ground SP2_GND_CONTACT_2`,
0.15 mm, fmax 4 GHz). 214-233 k steps, 340-364 s per net at about 1,000 MCells/s
(4-core cloud container, `OPENEMS_ENGINE=cpu`).

- **Shape.** Near-end CLK<-CS falls from -71.6 dB at 10 MHz to -51.1 dB at 100 MHz
  (19.9 dB/decade).
- **Reciprocity.** Driving either net gives the same near-end coupling within 0.3 dB at
  every reported frequency up to 2 GHz; the first solve differed by up to 6 dB at
  200 MHz.
- **Lines.** CLK 89.3 ohm, 239 ps; CS 81.5 ohm, 110 ps. The first solve's 86.2 and
  71.3 ohm had GC_IN, with its port onto the floating CONTACT_8 track, in the model.
- **noiserate.py** (aggressor at J1, receiver at J2, 3.3 V swing). Peak coupled voltage
  15.2 / 7.2 / 2.8 mV at 1 / 2 / 5 ns rise, falling as 1 / rise time as edge-driven
  crosstalk should. Against the tightest margin (0.165 V, ESP32-S3 datasheet v2.2
  Table 5-4) that is 11x / 23x / 60x.

**This corrects the entry below.** It gave 7.8-9.7 mV, at least 17x, and called the peaks
an upper bound. The floor lifted the low frequencies but the record also understated the
fast-edge content, so for a 1 ns edge the corrected peak is higher (15.2 mV) and the
headroom lower (11x). The GameCube side's levels and edge rate are still unknown, so no
rate is computed.

## 2026-12-30 — first emsim.py solve of a real board in the cloud container; noiserate margins

openEMS was built from openEMS-Project `4010365` (`update_openEMS.sh /opt/openems --python
--disable-GUI`; CSXCAD `4ccdcbf`, openEMS `74da1f2`, Python 3.13, numpy 2.6). Board:
AllTheFish's SP2 daughterboard (`hardware/sp2-board/AllTheFish_SP2_Daughterboard.kicad_pcb`
on `claude/sp2-board-design` at `1ccc0cd`, sha256 `8663ddf111b96c08…`; 36.5 x 19 mm, two
layers, 1.11 mm, eps_r 4.5, tan delta 0.02).

```sh
kicad/emsim.py AllTheFish_SP2_Daughterboard.kicad_pcb --net SP2_CLK=J1.4,J2.4 \
  --net SP2_CS=J1.7,J2.7 --net SP2_GC_IN=J1.6,J2.6 \
  --ground SP2_GND_CONTACT_2,SP2_GND_CONTACT_8 --res 0.15 --fmax 4e9 --out sp2-result.json
```

- **Timing.** 1.56 M cells per run; 84.6-94.6 k steps to -25 dB; 141-169 s per net at
  874-965 MCells/s on a 4-core cloud container (AVX2 CPU engine), against 12-14 min and
  140-180 MCells/s recorded earlier on a Ryzen 7 7730U.
- **Ports.** Against `SP2_GND_CONTACT_2` alone, only `SP2_CLK` and `SP2_CS` get ports.
  `SP2_GC_IN`, `SP2_GC_OUT` and `SP2_INT` find no reference copper on their J1 pads'
  layer. Adding `SP2_GND_CONTACT_8` gives `SP2_GC_IN` a port, but onto that net's 12.6 mm
  track, which has no DC path to the main ground: its result (S11 -0.44 dB, S21 -15 dB at
  200 MHz) is the floating-port artefact this README warns of, and it is excluded. A lead
  for the board, not a verdict: those three nets have no main ground copper beside their
  J1 pads on the same layer.
- **Lines** (effective, pads and ports included). SP2_CLK 86.2 ohm, 249 ps, 2.88 pF;
  SP2_CS 71.3 ohm, 120 ps, 1.68 pF.
- **Reciprocity.** CS <-> GC_IN near-end coupling agrees within 0.2 dB driven from either
  side; CLK <-> CS agrees at 1 GHz (-29.1 / -29.5 dB) but differs by up to 6 dB at
  200 MHz, where it is near -50 dB.
- **noiserate.py** (CLK <-> CS; aggressor driven at J1, the GameCube side; receiver at J2,
  the mainboard side; swing 3.3 V; rise 1, 2, 5 ns). Peak coupled voltage 7.8-9.7 mV at
  either end. Margins from the ESP32-S3 datasheet v2.2, Table 5-4 (VIH >= 0.75 VDD,
  VIL <= 0.25 VDD, VOH >= 0.8 VDD, VOL <= 0.1 VDD): 0.165 V (ESP32-to-ESP32 high level)
  is at least 17x the peak; 0.495 V (low level) at least 51x; a rail-to-rail driver's
  0.825 V at least 85x. The GameCube side's output levels and rise times are not known,
  hence the sweep and the three margins.
- **Caveat.** The peaks barely move with rise time (9.7 mV at 1 ns, 8.9 mV at 5 ns),
  which points to a low-frequency floor in the solved coupling rather than edge-driven
  crosstalk, so they are an upper bound. As always: 50 ohm ports, one-ended drive,
  derived values, not measurements. No rates were computed: no aggressor edge rate or
  sampling window was given.

## 2026-12-29 — the KiCad plugin shows screens

`kicad/stressrun.py` now captures every display on the board (the models kiboard knows)
at the end of the run and at each profile `screens_at_s`, as PNGs it writes itself (no
Pillow), with size and colour count; one colour is reported as blank. The plugin's result
dialog shows them as images under the verdict text (`ResultDialog`; sizing in `core.py`:
whole-number enlargement for small OLEDs, shrink-to-fit above 320 px).

Verification (local, QEMU from this repo's series): 26 tests in `test_stressrun.py` and
`test_stress_plugin.py`, including a real run of the fixture board whose ILI9341 (`j1`) is
captured at 1 s and at the end, 320x240 PNGs, blank with a blank image; a PNG decodes back
to its pixels; `pytest kicad/`: 67 passed, 1 skipped. Not verified: the dialog in a real
KiCad/wx, and a screen with real firmware drawing on it.

## 2026-12-29 — EM-1: firmware under stress from KiCad (kicad/stressrun.py, plugin)

`kicad/stressrun.py` boots an image on a board read from a KiCad design, adds a stress
profile's noise (bus noise, pin glitches, or per-net rates from `noiserate.py`), watches
the serial log and gives a verdict with reasons. A panic, an abort, an assert and a
watchdog trigger are always checked; device names are kiboard's ids (reference
designators), and an unknown one is refused before booting. The KiCad action plugin
(`kicad/plugin/qemu_esp32_stress/`) runs it from the PCB editor in a separate Python and
shows the verdict, noise, counters, kiboard's report and the serial log's tail. It keeps
per-board settings (`python`, `env` for QEMU_XTENSA/QEMU_BIOS) beside the board. This
completes EM-1's plan items; screens are the next step.

### Verification (local, QEMU built from this repo's patch series)

- `kicad/test_stressrun.py` and `kicad/test_stress_plugin.py`: 17 tests, including a real
  QEMU run of the fixture board (`carrier-touch.kicad_pcb`, blank image) with bus noise on
  its XPT2046 (`u2`), and a failing expectation. The plugin registers one action with
  stand-in `pcbnew` and `wx` modules, and none without them.
- Command line: a 3 s run with noise on `u2` and `j2` and glitches on GPIO0 passed
  (glitch counter 3); a profile naming a missing device was refused with the board's list.
- `python3 -m pytest -q kicad/`: 58 passed, 1 skipped.

### Not verified

The plugin's dialogs have not been run inside a real KiCad (no KiCad here). It uses the
SWIG `pcbnew.ActionPlugin` interface, which KiCad is moving away from in favour of its IPC
API.

## 2026-12-29 — EM-1: coupled-noise margins and bus-noise rates from a solve (kicad/noiserate.py)

`kicad/noiserate.py` turns an `emsim.py --out` result into, per victim net and aggressor,
the voltage a raised-cosine edge (given swing and 10-90 % rise) couples into each end,
against the receiver's datasheet noise margin; then, only from given inputs (aggressor
edge rate, receiver sampling window), a Poisson bit-error rate and the `boards.bus_noise()`
call. Owner choice: margin first, then an explicit rate. Plain Python, so the host-tool CI
runs it without numpy or openEMS.

### Verification (local)

- `kicad/test_noiserate.py`, 13 tests: a differentiating coupling S = j 2 pi f tau peaks at
  tau x the edge's slope within 0.1 % (1, 2 and 5 ns rises, and at the 8 / fmax band
  limit, where the guard refuses anything faster); a delay shifts the peak by exactly that
  delay; an irregular grid interpolates; the margin, rate, combination and command line.
- Three single-line mutants (transform sign, edge spectrum dropped, window left out of the
  rate) each fail the suite.
- `python3 -m pytest -q kicad/`: 40 passed, 2 skipped.

### Not verified

No real board has been solved here (no openEMS in this container). The solve's 50 ohm
ports and one-ended drive make the coupled voltage approximate for real CMOS drivers and
inputs; this is stated in every result. A KiCad action plugin, the rest of EM-1, is next.

## 2026-12-28 — exi-slave's intermittent "seq N after N": TRANS_DONE run late under -icount (patch 0053)

`exi-slave (v5.5.6)` failed once in Firmware in QEMU run
[52360926006](https://github.com/HelaFaye/qemu_esp32/actions/runs/52360926006) (PR #22, which
doesn't touch exi-slave), then passed on its re-run: `read 2: lba 1074 x1, declined once: FAIL
seq 11 after 11; 4 preparing polls`.

### Cause: the GP-SPI slave model, not ESP-IDF

Reproduced with master `3a55c63`: exi-slave built in `espressif/idf:v5.5.6`, QEMU from the
series (0001–0051, before master gained its own 0052), `check.py --icount 2`. On an idle host the bug showed once in about 8,000
reads (`--reads 200`, one run in 40). With 8–16 runs in parallel on 4 cores it showed more often:
2 of 240 runs in one loaded batch.

A scratch trace of the slave model caught both loaded failures at the same moment: the host's
`desel` was answered, its next `sel` came 2.4 µs (virtual) later, and the slave's TRANS_DONE,
due 1 ns after CS high, was still pending. So `CMD.USR` was still set, and `sel` armed a session
from the transaction that had just ended: the host read the same status (seq) twice, and the
firmware saw one transaction for two of the host's sessions (hence one extra preparing poll).
None of about 100 passing runs had a `sel` with TRANS_DONE pending.

Why: under `-icount` the TCG vCPU runs guest code while the main loop handles chardev input. So
virtual time moves during an `esp32s3.exi-host` command, and the host can't count on one virtual
timer having run before another. Two traced variants: the host timed its `desel` answer from the
command's own clock reading (`now + 2`) while `esp32s3_gpspi_slave_deselect()` read the clock
again (`now' + 1`), which was later than the answer 4 times in 245,664 desels (by up to 615 ns);
and a TRANS_DONE that was due could still be pending when the next command arrived (the failures).

ESP-IDF v5.5.6 vs v6.1.1: their `spi_slave` ISRs re-arm in the same order (reset, DMA re-link,
`restore_cs`, `user_start`, `post_setup_cb`), and `freeze_cs`/`restore_cs` do nothing on the S3.
That only v5.5.6 failed in CI is most likely exposure: the bug is rare and timing-dependent.

### Fix: patch 0053

- `esp32s3_gpspi_slave_select()` first completes a TRANS_DONE still due: CS falls again only
  after it rose, so a slave is never armed by a transaction that ended.
- `esp32s3_gpspi_slave_deselect()` takes TRANS_DONE's absolute time and
  `esp32s3_gpspi_slave_transfer()` the master's `now`: the EXI host orders its answers against
  TRANS_DONE from one clock reading (`desel`: `now + 1`, then the answer at `now + 2`).
- Regression qtest `/esp32s3/exi-host/session-late-trans-done`: the race needs two threads, which
  qtest doesn't have, so a test property `trans-done-delay-ns` (default 0) on `esp32s3.gpspi`
  holds TRANS_DONE back. The next `sel` must answer `ok 0` (unarmed), with TRANS_DONE raised,
  `DATA_BITLEN` 64 and 0xFF clocked back. It fails without the `slave_select` change (`ok 1`).

### A second intermittent failure in the same check: "INT not low while ready"

Under load it was the more common failure (5 of 240 runs in one batch, 3 of 240 in another). It
is in `check.py`: the driver sets `CMD.USR` (the READY status is then readable) and pulls INT low
in `post_setup_cb` just after. Traced: 48 ns later (median), 1.2 µs at most; a host `sel` landed
in that window in 233 of 63,840 READY arms. That ordering is ESP-IDF's, on silicon too. The
firmware guarantees INT goes low once the payload is armed, not before the status says so.
`check.py` read INT the instant it saw READY; it now waits up to `INT_ASSERT_NS` (100 µs). A
firmware that never pulls INT low still fails every read (checked with a mutant build: 6 of 6
`INT not low while ready`).

### Results (local)

| | result |
|---|---|
| `build.sh`, series 0001–0053 (after master's 0052, the ICM-45686 rates), fresh workspace | applies (`git am`) and builds |
| espressif-qemu.yml's 24 qtest suites, on that build | all pass, 111 tests |
| exi-slave on that build | 10 of 10 plain runs pass; 3 of 3 with `trans-done-delay-ns=50000` |
| new qtest without the `slave_select` change | fails (`ok 1`) |
| exi-slave, TRANS_DONE held 50 µs after `desel` (fault injected) | master's model: every read and write fails, all 12 with `seq N after N`, and 3 of the firmware-report checks (`15 FAILED`); with 0053: all pass |
| exi-slave, `trans-done-delay-ns=50000` on the final binary | all pass, 3 runs of 3 (master's binary refuses the property) |
| exi-slave, loaded, old `check.py` | master's model: 3 INT failures in 240 runs, no seq repeat; with 0053: 1 INT failure in 240 |
| exi-slave, loaded, new `check.py`, both at once | master's model 0 failures in 320 runs; with 0053 0 in 320 |
| exi-slave, final binary, idle | 30 of 30 pass |

Rows 4 onward were measured with the same change applied directly on 0051, before master's 0052 existed; 0052 touches only the ICM-45686.

The natural race was rare throughout (3 seq repeats seen in about 1,000 loaded runs before the
machine restarted, none in about 800 after), so the loaded comparisons don't show the seq fix
by themselves. The deterministic qtest and the fault injection do.

### Not verified

- CI for this branch.
- That `-icount` timer timing is the only way a slave can see a late TRANS_DONE; the
  `slave_select` change covers any cause.

## 2026-12-28 — patch 0052: the ICM-45686's output rates follow its config registers

- **Why:** SlimeVR-Tracker-ESP is adding a build option for a 102.4 Hz gyro (half the
  frames per sensor, for trackers carrying many). The model always made frames at
  204.8 Hz with accel in every second one, so the option could not be measured here.
- **0052:** `GYRO_CONFIG0` and `ACCEL_CONFIG0` ODR codes 3-12 set each rate (6553.6 Hz >>
  (code - 3)); frames come at the faster rate, the slower sensor marked absent (header
  bit clear, -32768) between its samples. Other codes, including 0 after reset, keep
  204.8/102.4: SlimeVR's default codes (0x8, 0x9) give the same frames as before.
- **Verified:** the 52 patches apply to BASE `7411393` (`git am`), and the tree equals
  the one built. `esp32s3-i2c-devices-test` 11/11 (new `imu_odr`: 102.4/102.4,
  204.8/51.2, 51.2/102.4; `imu` unchanged), `esp32s3-i2spi-test` 8/8. Other suites and
  the sanitizer run not repeated.
- **Not modelled:** the chip's own rate limits per power mode, and the timestamp field
  stays approximate.

## 2026-12-24 — meshcore-bare's intermittent abort: ESP-IDF's UART HCI transport takes one packet

Run [51494947981](https://github.com/HelaFaye/qemu_esp32/actions/runs/51494947981)
(`feat/exi-slave-writes`, `f2b67d3`): `meshcore-bare` failed on attempt 1 and passed on
attempt 2 of the same commit. node0 printed `assert failed: 0x403841d1 <cached disabled>:208`
31 s after boot, just after its phone connected. The job's own "Decode any backtrace" step
had failed: it looked for `toolchain-xtensa-esp32s3`, but espressif32 6.11.0 ships
`toolchain-xtensa-esp-elf`. The artifacts are on a blob host this session can't reach, so
the job log (all of node0's serial and HCI trace) was the evidence.

### Cause

Decoded against a local `build.sh` ELF whose segment sizes match CI's boot log exactly: the
abort is `nimble/transport/uart_ll/src/hci_uart.c:208`, `ble_transport_to_ll_acl_impl`'s
`assert(0)` when its TX pool is empty, reached from `ble_gatts_notify_custom` in the
firmware's `mesh_runtime` task. In ESP-IDF 5.4.1 that pool has one entry (`TX_Q_SIZE =
BLE_TRANSPORT_ACL_FROM_HS_COUNT + 1`, and `esp_nimble_cfg.h` fixes the count at 0), shared by
commands and ACL data. The entry is drained in the caller's task. NimBLE sends ACL data under
`ble_hs_lock` and commands under `ble_hs_hci_lock`. A phone connecting to a node that has a
response queued (here a 0x88 RX-log push, for the LoRa packet it heard while no phone was
connected) gets that notification from `mesh_runtime` within 10 ms, while the host task is
sending pairing's HCI commands. node0's HCI trace shows the notification, then advertising
off, the resolving list and privacy mode; the next notification aborted.

It is in the firmware's emulator flavor, not in a QEMU model or the bumble phone. The phone's
`GATT timeout` came after node0 had aborted. Upstream still has it: ESP-IDF master's
`esp_nimble_cfg.h`, and esp-nimble `nimble-1.10.0-idf`. The released image is not affected:
it uses the S3's own controller over VHCI. Full analysis and a report ready for
espressif/esp-nimble: `bluetooth/nimble_hci_uart_lock/README.md` (not filed).

### Fix

- `bluetooth/nimble_hci_uart_lock/`: an ESP-IDF component that wraps
  `ble_transport_to_ll_{acl,cmd}_impl` (`-Wl,--wrap`) in one mutex. The drain is
  synchronous, so the entry is free whenever the mutex is, and H4 packets can't interleave.
  The firmware's code and NimBLE's checks are unchanged.
- `firmware/meshcore-bare/build.sh` copies it into the emulator flavor only (the stock image
  has no wrap), then runs `check.py` on the ELF. `check.py` fails unless every call into the
  transport goes through the wrappers; `test_check.py` covers its failure cases.
- `firmware/meshcore-bare/stress_hci.py`: one node; the harness records the node's advert off
  the air hub and replays it, so each of 30 cycles has a push queued when the phone connects
  and pairs. A step in `firmware.yml`'s `meshcore-bare` job.
- `firmware.yml`: the decode step finds addr2line in either toolchain package and also reads
  the stress run's logs. `bluetooth/nimble_hci_uart_lock/**` now triggers the workflow.
- AGENTS.md: NimBLE-over-UART emulator builds must link the lock.

### Results (local, QEMU from the series at master `c2fe67e`)

- Without the lock: `two_nodes.py` aborted 1 run in 12 (`:208`, the CI backtrace).
  `stress_hci.py` aborted 6 runs in 6, at cycles 5–15: four at `:208`, and two at `:180`,
  the same race the other way (`ble_transport_to_ll_cmd_impl`: LE Read Remote Version on
  connection complete, finding the slot held by the notification).
- With the lock: `stress_hci.py` passed 16 runs in 16 (480 pairings, each with the push).
  `two_nodes.py` passed 30 runs in 30: 20 on the first build, and 10 after the component
  moved to `bluetooth/`, with the same source. `check.py` passes, and fails the image
  without the lock.

### Found on the way (not fixed here: meshcore-bare's own code)

- Its companion response queue (`companion.c`: `_tx_queue`, `_tx_count`) has no lock, yet
  `mesh_runtime` (every 10 ms) and `companion_rx` (after each command) both drain it through
  `ble_companion_flush_pending()`. A first stress design sent a command every cycle and hit
  this in 5 runs of 10: `_tx_count` wrapped and the node sent thousands of stale
  notifications. That is not the transport abort. The stress
  now sends one command (setting the clock, as `two_nodes.py` does), which keeps it out of
  the way. Worth reporting to mytechnotalent/meshcore-bare-esp32s3.
- `hal_uart_start_tx()` ignores `uart_tx_chars()`'s return value, so a byte is lost when
  the UART FIFO is full. It is in the upstream report; not seen here, since each packet is
  at most 32 bytes.
- On this QEMU, `__assert_func` reports the flash cache as disabled (`<cached disabled>`) even
  while code runs from flash. Not investigated: the cache-status model.

### CI evidence

- Firmware in QEMU [51507326577](https://github.com/HelaFaye/qemu_esp32/actions/runs/51507326577)
  on `aa52760` (branch `claude/youthful-pasteur-5dv8gg`): `meshcore-bare` passed. Its log
  shows `test_check.py`'s four cases, `check: ok` on the built ELF, `two_nodes.py` all ok,
  and `stress_hci.py` `cycles: 30 of 30`.

### Not verified

- Real ESP32-S3 hardware with an external controller on UART: the same window should exist
  there, but that is unmeasured.

## 2026-12-24 — ASan/UBSan run of the QEMU model tests; patch 0051

The model code changed in 0047 (EXI host and GP-SPI persistent chip select) and 0050 (the
EXI host's line buffer), so `docs/testing.md` asks for a sanitizer run. A second build was
configured with `--enable-asan --enable-ubsan`. All 24 suites ran with
`ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1`, and each log
was searched for sanitizer reports.

- **No AddressSanitizer or UndefinedBehaviorSanitizer report in any suite.** 23 suites passed
  first time.
- **`esp32s3-exi-host-test` failed twice on test synchronisation**, which relied on host time
  in a slower build:
  - `soft-reset-pending-transfer`'s 50 µs sleep lost a race to the reset;
  - `read_reply`'s try limit of about 1 s ran out on `max-transfer`'s 16 KiB line.
- **0051 fixes both.** The first test now waits for the received byte in W0; the second uses a
  30 s host-time bound for hangs. Under the sanitizers the suite then passed 5 runs of 5, and
  the normal build passes too.

## 2026-12-24 — exi-slave reports on UART0

The fixture's `exi-slave:` reports now go to UART0 through the UART driver, which blocks
rather than drops. Before, they went to the USB-Serial-JTAG console, which ESP-IDF silently
drops while its SOF-based connection monitor judges the host gone. That happens on hardware
too.

Under AllTheFish's P4 harness, the console lost a report line in 2 of 21 runs. A diagnostic
build counted one failed `printf` (`EIO`) where the line went missing. The trigger was not
reproduced in 120 further runs:
- 60 with a tick-gap diagnostic (at most 2.0 ms);
- 40 with the unmodified firmware;
- 20 with the host saturated.

The QEMU model raises SOF every 1 ms of virtual time while a host is attached.

Local, ESP-IDF v6.1.1:
- `check.py` passes at both clocks, with 17 of 17 reports on UART0;
- P4, 40 runs: no report line lost in any. 39 passed; the other crashed in the AllTheFish
  runner's trace polling, since fixed.

The 27 MHz read turnaround under `--icount 2` fell from about 4000 to about 420 µs of virtual
time. The console `printf` was in the loop.

## 2026-12-24 — exi-slave writes (`exi-slave-3`)

The fixture gains the write half of protocol v2, as AllTheFish's P3 mock already runs it,
with one addition for a slave that is sometimes between transactions:
- `0x20` from idle takes the state to 3 (receiving), and the slave arms status plus room for
  the payload;
- the host clocks the payload only after reading state 3, or declines by deselecting after 8
  bytes, in which case the write stays armed;
- status byte 4 carries the result: 1 matched, 2 mismatched or short.

`check.py` adds `--writes` (default 6): every third write corrupts byte 100, every third
first declines. It checks the status, sequence numbers and result byte, and the firmware's
reports.

Local, ESP-IDF v6.1.1, `--icount 2` at 27 MHz and 1 MHz: all 6 reads and 6 writes pass.
4 matched, 2 mismatched at byte 100, and 2 declined writes re-armed.

## 2026-12-24 — patch 0050: the EXI host's command line fits its advertised maximum

The EXI host advertises 8192-byte transfers, but its 16384-byte line buffer couldn't hold
8192 bytes of hex plus `xfer HZ ` or `clk HZ `. `receive()` silently dropped what didn't fit
and ran the command anyway, so the result depended on the prefix's length:
- an odd cut failed with `err hex bytes`;
- an even cut clocked fewer bytes with `ok`. Locally, `clk 27000000 ` with 8192 bytes clocked
  8185.

0050 sizes the buffer from `XFER_MAX` and refuses an over-long line whole
(`err line too long`). The new `max-transfer` qtest fails without the fix and passes with it.

Local: the series 0001–0050 applies to BASE. All 24 suites in `espressif-qemu.yml` pass, 109
tests. AllTheFish's fixture and P4 bridge use at most 1 KiB a command, so they were never
affected. Multi-sector reads above 4 sectors (more than 4 KiB) needed this.

## 2026-12-24 — spi-slave contract under ESP-IDF v6.1.1: driver change, not a model fault

Under ESP-IDF v6.1.1, AllTheFish's pin, the `align` stage failed 4 checks; v5.5.6 passed. The
cause is a deliberate driver change:
- v6.x dropped `spi_slave_queue_trans`'s word-aligned, whole-bytes rx check;
- buffers go through `spicommon_dma_setup_priv_buffer` instead, so a misaligned rx buffer gets
  `ESP_ERR_NO_MEM` (wrapping `ESP_ERR_INVALID_STATE`) and a 12-bit length is accepted;
- the accepted transaction then took the host's next transfer, which caused the other two
  failures.

The stage now asserts each major version's rules, and an unreviewed version fails. The host
completes anything a version accepts, through the public API only.

The `exi-slave` CI job becomes a matrix over v5.5.6 and v6.1.1.

Local, v6.1.1: the contract passes, all stages. Recorded under both versions: the model writes
up to the next 4-byte boundary past an rx length. Details are in
`firmware/spi-slave-contract/README.md`.

## 2026-12-23 — PR #8 brought up to master (through PR #7): its patch is now 0049

PR #7's patch became 0048 on top of master's 0045–0047. This branch's GPIO input-matrix patch, numbered 0046, is
regenerated as `0049-esp32s3.gpio-route-pads-into-peripheral-input-matrix.patch` on top of 0001–0048, keeping
its author, date and message; it applied with one hunk offset by a line. Local: the series 0001–0049 applies to
BASE; every qtest in `espressif-qemu.yml` passes (24 suites, 108 tests, `peripheral_input_matrix` among them).

## 2026-12-23 — PR #7 brought up to master: its patch is now 0048

master had gained its own 0045 (MWDT), 0046 and 0047, and `build.sh` applies patches in name order, so PR #7's
`0045-esp32s3-gpspi-slave-reset-and-gdma-chain-tests.patch` would have gone in before them. It is regenerated as
`0048-esp32s3.gpspi-test-reset-recovery-and-GDMA-chains.patch` on top of 0001–0047, keeping its author, date and
message; only the test-registration hunk needed redoing. Local: the series 0001–0048 applies to BASE;
`esp32s3-exi-host-test` 9/9 (the two cases from this PR among them).

## 2026-12-23 — exi-slave protocol v2: readiness by polling, payload in the same chip select

`firmware/exi-slave` now speaks protocol v2 of AllTheFish's
`docs/engineering/sp2-p4-bridge-contract.md`, and `version.txt` is `exi-slave-2`.

- Every session starts with the 8-byte header/status exchange: `A7 F1`, seq, state.
- A read is ready after 3 polls.
- The slave then arms the status (ready) and the payload as one transaction, and the host
  clocks the payload in the same chip select.
- A host that declines (deselects after 8 bytes) gets the payload armed again.
- INT still goes low while the payload is ready, but a host never needs it. Dolphin drives
  EXI channel 2's interrupt from SP1, which is why v2 exists.
- v1's separate payload transaction left a window between the header and the armed payload.

`check.py` runs every session with the EXI host's `sel`/`clk`/`desel` (patch 0047) and
declines every third ready payload.

### Verification (local, 2026-12-23)

- Built with ESP-IDF v6.1.1 (`espressif/idf:v6.1.1@sha256:2b4f966c…`); `flash.bin` sha256
  `f2bec27d…68e0`.
- `check.py --icount 2 --reads 24` at 27 MHz and at 1 MHz:
  - all reads ok, each with exactly 3 preparing polls and the payload in the ready session;
  - INT low while ready and released after;
  - the firmware reports 24 of 24 full-length reads, and 8 of 8 declines at 64 bits.
- Turnarounds are virtual time and include the host's 20 µs waits whenever the slave was
  between transactions: not a latency figure.
- Not shown: a real ESP32-S3, a real EXI host or Dolphin (that is AllTheFish P4's next step).

## 2026-12-23 — Persistent chip select on the EXI host (patch 0047)

A GameCube host runs several EXI operations under one chip select and decides what to clock
next from what came back: the status bytes first, then the payload. `esp32s3.exi-host`
framed exactly one transaction per `xfer`, so a Dolphin EXI session (AllTheFish P4, the
Dolphin ↔ QEMU bridge) could not be expressed. Patch 0047:
- adds `sel`, `clk HZ HEX` and `desel`;
- splits the GP-SPI slave transfer into select, clock and deselect:
  - select takes the armed TX data once, because the GDMA model reads from a chain's head
    on every call;
  - deselect delivers the received bytes and raises TRANS_DONE with `DATA_BITLEN` from the
    bits clocked;
- makes `xfer` select, clock and deselect, so it behaves as before.

### Verification (local, 2026-12-23)

- The series 0001–0047 applies to `BASE` and gives the tree that was built and tested.
- `esp32s3-exi-host-test`: 7/7. The 4 existing cases are unchanged. The 3 new ones cover a
  16-byte transaction clocked as 4 + 4 + 8 bytes, a short session, and an unarmed select and
  misuse.
- Every qtest in `espressif-qemu.yml`: 24 suites, 105 tests, all passing.
- `firmware/exi-slave` (ESP-IDF v6.1.1 image), `check.py --icount 2 --reads 24` at 27 MHz and
  1 MHz: all reads ok, 24 of 24 at the full length.
- Not shown: anything about a real EXI host or ESP32-S3; the slave's partial-session
  behaviour follows the driver contract and has not been checked against the chip.

## 2026-12-23 — emsim: merge, run timing; emsplan.py split planner

Branch `claude/emsim-merge`:
- `emsim.py --merge` joins results of one model solved by several processes, each with
  its own `--excite` nets and engine. It refuses mismatched inputs, settings or ports, and
  a net that comes from more than one result.
- Each run records its timing: cells, steps, timestep, solver seconds and MCells/s from
  openEMS's own statistics file (`Run(..., dump_statistics=True)` writes
  `openEMS_stats.txt`), plus engine, wall seconds, `EMSIM_DEVICE` and `EMSIM_ALONGSIDE`.
  It no longer needs openEMS's console output.
- `kicad/emsplan.py` builds per-device speed profiles from those records and plans
  net-to-device splits. It does an exhaustive search up to 20,000 assignments, then a
  greedy one, simulating each device's speed as others start and finish.

### Verification (local, 2026-12-23)

- `pytest kicad/ la/`: 47 passed, 2 skipped. `test_emsplan.py` has 10 tests:
  - its laptop fixture reproduces the measured concurrent run, 670.7 s;
  - the APU is told to use AVX2 alone;
  - devices with their own memory are told to split;
  - an unmeasured pairing is refused.
- The merge was checked on the AllTheFish daughterboard result split in two and merged:
  the reduction is identical to the original.
- A small real solve (openEMS-Project `71dec6f`, AVX2 engine, in the container) wrote a
  complete timing record.
- Measured on an AMD Ryzen 7 7730U APU, AllTheFish daughterboard, 1.59 M cells:

  | Plan | Wall time |
  |---|---|
  | AVX2 alone, two nets one after the other | 616 s |
  | AVX2 and the integrated GPU at the same time | 674 s |

  The GPU engine ran only with `HSA_OVERRIDE_GFX_VERSION=9.0.0` and its plugin built for
  gfx900; built for gfx90c it aborts in HIP's xnack check.

## 2026-12-23 — Board nets in openEMS (kicad/emsim.py), line delay in la/pinsim.py

`kicad/emsim.py` reads a two-layer `.kicad_pcb` (tracks, pads, vias, filled zones, the board's
stackup) into an openEMS FDTD model and solves chosen nets between two pads each: a 50 ohm
lumped port at each pad to the nearest reference copper, routed so it crosses no other copper
(another net's, or the net's own track), one run per net. The result is the raw S-parameters
and a reduction per net: S11/S21 at 200 MHz, 500 MHz and 1 GHz, near- and far-end coupling to
each other net, and the net as a uniform line (Z0 and one-way delay from S11/S21 over
200 MHz–1.5 GHz). `--board-json` turns the line into `la/pinsim.py`'s per-pin `c_trace` and
the new `delay_s`, which shifts every edge after the first by the line's delay. openEMS is
optional and not vendored (GPLv3); CI runs `kicad/test_emsim.py`, which needs no openEMS.

### First use: AllTheFish's SP2 daughterboard (derived values)

Board `AllTheFish_SP2_Daughterboard.kicad_pcb` at HelaFaye/AllTheFish `93b80e8` (branch
`claude/sp2-board-design`), five EXI nets edge finger (J1) to Samtec header (J2), reference
`SP2_GND_CONTACT_2`/`_8` plus a console-ground bar and finger tabs (`--reference`, an
assumption for the console's side), 0.15 mm cells, fmax 4 GHz.

| Net | Z0 (ohm) | td (ps) | C (pF) | S21 at 200 MHz / 1 GHz (dB) | Worst coupling at 200 MHz (dB) |
|---|---|---|---|---|---|
| SP2_CLK | 83.3 | 259 | 3.11 | −0.37 / −1.68 | −25.6 (GC_IN) |
| SP2_GC_OUT | 88.1 | 234 | 2.66 | −0.81 / −2.62 | −17.2 (CS) |
| SP2_GC_IN | 100.2 | 236 | 2.35 | −0.68 / −4.05 | −17.6 (CS) |
| SP2_CS | 102.4 | 163 | 1.59 | −0.73 / −4.45 | −17.2 (GC_OUT) |
| SP2_INT | 89.0 | 276 | 3.10 | −0.53 / −2.06 | −19.1 (GC_OUT) |

Each run converged (−25 dB energy in 80,745–86,128 steps, 12.6–14 min, 1.59 M cells); the
whole solve took 71 min. Near-end coupling is the one reciprocal pair (S_ij = S_ji) and is
a check on the ports: driven from either net it agrees within 0.13 dB for every pair
stronger than −20 dB (CS↔GC_IN −17.61/−17.60 dB) and within 0.85 dB for all (CLK↔INT at
−26 dB). Far-end coupling is not reciprocal between the two runs and differs by up to
3.3 dB (CLK↔INT at −31/−35 dB). A first solve with
ports that crossed other fingers, ran along their own track or ended on a floating ground
gave S21 of −4 to −15 dB on three nets; those ports are what the blocking rules and the
`--reference` option fix (tests in `test_emsim.py`).

### Verification (local, 2026-12-23)

- `pytest kicad/ la/`: 36 passed, 2 skipped; `test_emsim.py` 8 passed, including an ideal
  line's Z0 and delay recovered by `line_params`.
- openEMS-Project `71dec6f` (openEMS v0.37.0-102-g37022fc, CSXCAD `ff72b26`), built with
  `update_openEMS.sh --python --disable-GUI`; not in CI.
- Not shown: anything on hardware. These are effective values (pads and port inductance
  included) for one geometry, stackup and port choice.

## 2026-12-22 — GP-SPI slave DATA_BITLEN for short transfers (patch 0046)

Patch 0044 set `SLAVE1.DATA_BITLEN` to the bits received less one for every slave transfer.
ESP-IDF v6.1.1 `spi_slave_hal_store_result()` (`components/esp_hal_gpspi/spi_slave_hal_iram.c`)
adds the bit back only when the register reads the armed length less one; its comment says a
shorter transfer reports the length sent. So the driver gave `trans_len` 15 for a 16-bit partial
transfer instead of the 16 its documentation describes. Found by `HelaFaye/AllTheFish`'s
SPI-slave runtime test (`firmware/sp2-exi/driver_runtime_main.c`), which currently accepts 15 as
a known model limitation. Patch 0046 takes the armed length from the TX DMA chain: reaching it
gives the length less one (also when the master clocks more, so `trans_len` reads the length);
a shorter transfer gives the bits received. Without a TX DMA chain (W0–W15) a transfer still
counts as complete. This follows the driver's contract and comment; ESP32-S3 silicon behaviour
for short transfers is not measured.

### Verification (local, 2026-12-22)

- `build.sh` series (0001–0046) applies; `esp32s3-exi-host-test` passes 4/4, including the new
  `dma-bitlen` case (complete and over-length transfers against a 16-byte chain read 127) and the
  updated `dma` case (8 of 16 armed bytes reads 64).
- Every qtest in `.github/workflows/espressif-qemu.yml` passes (24 suites, 102 tests).
- `firmware/exi-slave` built with ESP-IDF v6.1.1 (`espressif/idf:v6.1.1@sha256:2b4f966c…`):
  `check.py --icount 2 --reads 24` passes at 27 MHz and 1 MHz (`all reads ok`, full length 24 of 24).
- AllTheFish SPI-slave runtime test on the patched QEMU: PASS on two boots in three runs, partial
  `trans_len` 16 on every boot.
- Separately observed there (no model change): ESP-IDF's USB-Serial-JTAG connection monitor runs in
  the tick hook, and `SysTickIsrHandler` replays missed ticks back-to-back; when the tick is serviced
  four or more ticks late in emulation (seen around `spi_slave_free`/`spi_slave_initialize`), the
  monitor sees one SOF and then none, and the console drops writes until the next SOF. The SOF timer
  itself runs on the virtual clock like the systimer; guests that must not lose console lines should
  wait for `usb_serial_jtag_is_connected()`.

## 2026-12-22 — ESP32-S3 watchdog stages take effect (patch 0045)

The shared Espressif timer-group model (`hw/timer/esp_timg.c`) applied the MWDT's stage
actions, prescaler and hold values only on a `WDTCONFIG0` write with `CONF_UPDATE_EN`
(bit 22). ESP32-S3 has no such bit (no `wdt_conf_update_en` in ESP-IDF's S3
`timer_group_struct.h`; the S3 `mwdt_ll.h` never writes it), so on the `esp32s3` machine
every stage stayed OFF: the Task Watchdog and the interrupt watchdog never fired. It was found
in `HelaFaye/esp32-fan-array-driver`, whose control-task watchdog could not be shown to fire
in QEMU (that repo's `docs/VALIDATION.md`). Patch 0045 adds a class flag set for S3 only, so
`WDTCONFIG0`–`WDTCONFIG5` take effect when written; write-protection still applies.

### Verification (local, 2026-12-22)

- `build.sh` series (0001–0045) applies; `esp32s3-mwdt-test` passes 4/4, and fails its first
  case with the S3 flag cleared.
- Every qtest in `.github/workflows/espressif-qemu.yml` passes (24 suites, 101 tests).
- `esp32-fan-array-driver` on the patched QEMU, built with ESP-IDF v5.5.6: the output-disabled
  boot smoke and the controller fixture both stay clean past the 5 s Task Watchdog timeout; an
  image that hangs its Core 1 task reports `Task watchdog got triggered … fan_rt_ctrl (CPU 1)`
  1 s after the hang (its watchdog timeout) and panics.
- Not run locally: this repo's `firmware.yml` guests (meshcore-bare, gpio-validate, exi-slave,
  gbagate, T-Deck, T-Display-S3, …). With watchdogs now able to fire, a guest that starves its
  idle tasks in emulation could newly reset; that workflow runs on this branch's push.

## 2026-12-19 — PR #7 exact-master-base CI passed

PR [#6](https://github.com/HelaFaye/qemu_esp32/pull/6) is merged at
`79ab3c1a3189337cf761bd5d4b4d9ea1d86e10ff`. PR
[#7](https://github.com/HelaFaye/qemu_esp32/pull/7) has been retargeted to `master`, with
base SHA exactly `79ab3c1a3189337cf761bd5d4b4d9ea1d86e10ff`. Current branch head:
`4de6eac613e000b8c51843bf173e8c3251933de4`.

The PR effective diff is limited to:
- patch 0045, adding chained TX/RX GDMA descriptor and pending-reset/re-arm qtests;
- `docs/plan.md`, `docs/progress.md`, `docs/testing.md`, and the patch catalogue.

All current-head workflows passed:
- PR Espressif patch/build/QTests [50532758027](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532758027).
- Push Espressif patch/build/QTests [50532752937](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752937).
- Firmware in QEMU [50532752981](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752981).
- Legacy ESP-IDF 4.1 examples [50532752932](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752932).

The exact-base QTest log confirms all five EXI-host cases: buffer, single-descriptor DMA,
chained descriptors, pending-reset/re-arm and wait/INT. The current reset diagnostic and
assertions prove that the GP-SPI completion timer is cancelled, no stale `TRANS_DONE` arrives
after the old deadline, and a subsequent transfer succeeds. The test host's separate virtual
CS timer still completes; this is not a physical mid-byte CS-abort test.

AllTheFish's exact PR #6 downstream integration [50532005825](https://github.com/HelaFaye/AllTheFish/actions/runs/50532005825)
also passed 24 synthetic two-phase reads at each of 27 MHz and 1 MHz using the exact QEMU PR #6
merge SHA. Keep the AllTheFish pin on that #6 SHA until PR #7 merges and the exact resulting
master SHA passes the downstream fixture.

PR #7 is now eligible for integration review/merge. It has no submitted reviews or open review
threads; no merge has been performed in this update. Its advertised 8 KiB EXI-host command
limit still exceeds the 16,384-byte line buffer once command text is included. The current
AllTheFish fixture is at most 1 KiB; track a focused bound fix before relying on the full
advertised maximum.

The results remain emulator-only. No physical SPI edge timing, CS-abort, GameCube EXI
arbitration/DMA, silicon GDMA prefetch/cache behavior, or board electrical qualification
is established.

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

## 2026-12-22 — ESP-IDF spi_slave contract tests (firmware/spi-slave-contract)

**Branch:** `test/esp32s3-spi-slave-contract` (from `master` at `dbb1aaf`)

Added `firmware/spi-slave-contract`, an ESP-IDF v5.5.6 app, and its `check.py`, which plays
the master through `esp32s3.exi-host` (0044). Each row of the driver's contract (from v5.5.6's
`spi_slave.rst`, `spi_slave.c`, `spi_common.c`, `spi_slave_hal_iram.c`) is a stage; the
README's table lists what each asserts. CI: two steps in `firmware.yml`'s `exi-slave` job.

### Results (local, QEMU built from master's patch series)

All checks pass, three runs in a row. Two firmware mutations each fail it: READY never
asserted (the ready stage, and ownership's transfers then run ahead of the slave), and results
retrieved at once (the dropped-result check).

Found on the way:

- **Recorded, not asserted:** the docs say an overlong transfer's `trans_len` is `length`; on
  the S3 the HAL never gives the peripheral the length (`spi_ll_slave_set_rx/tx_bitlen` are
  empty), and the HAL's comment says a short transfer counts its bits. The model stores bits
  received less one: short 4 bytes reads 31, overlong 12 bytes 95. Which is right is a board
  measurement; changing the model waits for it.
- **Recorded, not asserted:** v5.5 accepts a 6-byte rx length (not a multiple of 4) but rounds
  the RX DMA descriptor up to 8 (`spi_common.c`); on the model the DMA writes 2 bytes past the
  buffer. spi_slave.c says the peripheral stops it on these chips; unmeasured.
- The driver keeps `queue_size` waiting descriptors plus the armed one, and its ISR drops a
  result that finds the `queue_size`-deep result queue full (an unchecked
  `xQueueSendFromISR`): asserted, as the reason retrieval is mandatory.
- The interrupt watchdog (working since 0045) ends a test that holds interrupts off for 1.5 s;
  this app turns it off.
- **Open:** on the emulator, the USB Serial/JTAG console lost two lines written back to back
  (the driver's error line and the next stage's `ready`); this app's console is UART0. Not yet
  investigated in the USB Serial/JTAG model (0007, 0025).
- **Open:** GPIO14, open drain with the pull-up and its output 1, reads low until it is first
  driven low and released (`ready_level=0` in the start line). Not yet investigated in the
  GPIO model.

### Verification boundary

Emulated: the driver's software contract against 0044's slave model. Not shown: a real
ESP32-S3's `trans_len` and DMA stop behavior, turnaround on silicon, or any board's
electrical reliability at 27 or 32 MHz (Espressif specifies up to 60 MHz under its stated
conditions; that is not a board measurement).
