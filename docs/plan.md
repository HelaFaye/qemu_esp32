## 2026-12-19 — PR #7 exact-base integration gate

PR #6 is merged at `79ab3c1a3189337cf761bd5d4b4d9ea1d86e10ff`; PR #7 is directly based
on that master SHA and its exact-base CI passed on head `4de6eac613e000b8c51843bf173e8c3251933de4`.
All four workflows passed: [PR patch/build/QTests 50532758027](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532758027),
[push patch/build/QTests 50532752937](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752937),
[firmware matrix 50532752981](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752981),
and [legacy ESP-IDF 4.1 50532752932](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752932).
All five EXI-host qtests passed, including chained descriptors and pending-reset/re-arm.

PR #7 can proceed to integration review/merge. After merging, update the AllTheFish SP2 pin only
to the exact resulting master SHA and require its ESP-IDF v6.1.1 fixture to pass 24 reads at 27 MHz
and 24 at 1 MHz before claiming the new revision integrated. Keep the current #6 pin otherwise.

The 8 KiB EXI-host command-limit/16 KiB line-buffer mismatch remains a separately tracked
boundary issue; the AllTheFish fixture uses at most 1 KiB. Emulator results do not establish
physical CS-abort, EXI timing, DMA/cache coherence, or electrical behavior.

# Plan

What comes next for the emulated boards, in order. Each item is done when real firmware
runs it as a test case in CI (`firmware/`), with qtests for the device models it needed
([testing](testing.md)).

## 1. gbagate's boards

| Item | State |
|---|---|
| devkit, supermini, carrier-touch: tasks, card, screen, inputs (`firmware/gbagate/boards_check.py`) | Done |
| carrier-knob | Waiting on gbagate's knob carrier image |
| ESP-NOW between two gbagate nodes: its current Wireless Adapter (RFU, GB-Link mode 0x07) peer path | To do: Wi-Fi frames between QEMUs (section 3, "A shared 2.4 GHz air") |
| The AGB-015 radio path, once gbagate has it | Section 3 |

## 2. SlimeVR-Tracker-ESP

| Item | State |
|---|---|
| Boot, RMT LED, LittleFS, Wi-Fi, UDP discovery and session (`firmware/slimevr/check.py`) | Done |
| Two ICM-45686s: found, calibrated at rest, rotation that follows the IMU's true attitude | Done (patches 0024, 0027) |
| Battery ADC: `analogReadMilliVolts()` fails, "Calibration required eFuse bits not burnt" | To do: the eFuse's ADC calibration words, then a voltage set at run time on the pin's ADC channel |
| UDP under load: `endPacket(): could not send data: 12` at 100 rotation packets a second | To do: find what holds the transmit buffers (the Wi-Fi model's TX completion, or lwIP's pool) |
| The LED's color, not only that frames reached the RMT | To do: a WS2812 on the RMT's pin, decoded to a color the check reads |

## 2.5 Fan-array hub over I2SPI

The fan-array hub uses the same I2SPI v3 selector plane as the SlimeVR sensor chain, but
the selected target is a locally powered ESP32-S3 fan hub rather than a sensor behind a
remote sensor-rail switch. The fan-hub selector's four-byte identity status uses bit 4
for the live `SPI_TRANSACTION_READY` input and bit 5 for `SPI_READY_SUPPORTED`.

| Item | State | Done when |
|---|---|---|
| I2SPI fan-hub selector READY model (patch 0031) | **Implemented; CI passed** | The I2SPI QEMU node has a per-node `ready` GPIO input and `fan-hubs=` property; identity reads expose bits 4/5 from the live pin; fan-hub nodes ignore remote sensor-power commands and remain selectable as locally powered targets. |
| Selector readiness qtest | **Passed** | `esp32s3-i2spi-test/fan-hub-ready` checks default-low, live high/low transitions, status capability, reset behavior, power-command isolation and selection without `SET_SENSOR_POWER`. |
| ESP32-S3 SPI-slave transport model | To do | Model one 64-byte queued transaction at a time, completion/READY transitions, request then separate response-poll exchange, malformed frames and bounded timeout behavior. |
| Fan-hub application endpoint/lease model | To do | Exercise the V1 64-byte codec, endpoint operations, duplicate/stale sequence behavior, finite lease expiry and Core 0/Core 1 effect boundary in a fan-hub-specific qtest or firmware-in-QEMU test. |

**Important limit:** patch 0031 tests the selector's GPIO/status representation. It does not
model the ESP-IDF SPI-slave driver, queue ownership, the 64-byte request/response transaction,
the portable endpoint or physical READY timing. The existing ICM-45686 device is only a
stand-in SPI target for checking that a locally powered fan-hub selector can gate chip
select; it is not a fan-hub endpoint.

Patch-series source: `patches/espressif-qemu/0031-i2spi-fan-hub-ready-input-and-qtests.patch`.
The authoritative device test remains `esp32s3-i2spi-test`, which now includes a dedicated
fan-hub READY test. CI evidence and remaining boundaries are tracked in
[`progress.md](progress.md).

## 2.6 ESP32-S3 GP-SPI slave transport

Patch 0044 adds a low-level GP-SPI2/3 slave model and a test-side host. This is distinct
from the application-level I2SPI fan-hub protocol in section 2.5: it models one CS-framed
full-duplex SPI transfer into or out of the ESP32-S3, not a queued application endpoint.

| Item | State | Done when |
|---|---|---|
| GP-SPI slave register/buffer/GDMA path and test-side EXI host (patch 0044) | Implemented; initial QEMU and firmware CI passed | Real ESP-IDF slave firmware runs the synthetic two-phase exchange against the model; current coverage and limits are in `docs/progress.md`. |
| Linked GDMA descriptor boundaries, partial RX descriptor writeback, reset during pending completion and re-arm (patch 0048; was 0045) | **Exact-master-base CI passed; PR #7 ready for integration review** | Qtests cover chained TX/RX descriptors, data continuity across boundaries, partial RX writeback, reset cancellation of the pending GP-SPI completion, and successful re-arm. PR workflow [50532758027](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532758027), push workflow [50532752937](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752937), firmware matrix [50532752981](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752981), and legacy ESP-IDF [50532752932](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752932) all passed on head `4de6eac`; PR #7 is based on master SHA `79ab3c1a`. After PR #7 merges, validate its exact merge SHA in AllTheFish before advancing that pin. |
| GPIO-matrix peripheral input routing (patch 0049; was 0046) | **Patch/build/qtests green; PR #8 draft pending companion workflows on current head** | Code head `4e1e37b` passed [50529153897](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153897), including `peripheral_input_matrix` and all EXI-host qtests. Legacy ESP-IDF [50529393561](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529393561) passed on `d6479179`. Firmware matrix [50529153900](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153900) had 7/9 jobs passed with `gbagate` and `fault-injection` active. Current PR head `8af3a008` has fresh patch [50530053134](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530053134), build/test [50530045660](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045660), firmware [50530045680](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045680), and legacy [50530046066](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530046066) checks active. Keep draft until those settle. Direct IO_MUX bypass/APB timing and bit-edge slave model remain gaps. |
| GP-SPI slave pin waveforms (SCLK, MOSI, MISO, CS) | To do | Emit slave-side edges into the logic analyzer and compare an actual ESP32-S3 capture; do not infer edge timing from byte-level qtests. |

**Boundary:** the EXI host remains a test-side GP-SPI master, not a GameCube EXI controller.
These qtests establish emulator state/descriptor behavior only. They do not validate the
GameCube bus, electrical idle/drive behavior, EXI address/arbitration/DMA or silicon timing.

## 3. ESP-SDR: the radio as a software-defined radio

The ESP32's receiver can hand its raw ADC samples to the CPU through a debug "dump
engine", and on the S3 the same engine can play samples out through the transmit DAC.
Three projects use it:

- [ESPARGOS/esp-sdr](https://github.com/ESPARGOS/esp-sdr) (ESP-IDF, GPL-3.0):
  receive only, on the whole family. On the S3: 80, 40 and 16 MS/s snapshots of up to
  16,380 samples, a continuous ring, spectra, and a line-based serial protocol (`INFO`,
  `FREQ`, `CAP16`, `CAP20` with CRC32) over UART0 or USB Serial/JTAG.
- [cyber-murmel/esp-sdr-zephyr](https://github.com/cyber-murmel/esp-sdr-zephyr) (Zephyr,
  GPL-3.0): its library adds transmit, I/Q playback through the DAC at 40 or 80 MS/s,
  and modems (GFSK, 802.15.4, OFDM), osmosdr and SoapySDR apps. Its
  [S3 register reference](https://github.com/cyber-murmel/esp-sdr-zephyr/blob/main/doc/dev/registers-esp32s3.md)
  is the specification this emulation follows.
- [ESPARGOS/SoapyESPSDR](https://github.com/ESPARGOS/SoapyESPSDR) (GPL-3.0): a SoapySDR
  driver for the ESP32-S31's streaming firmware over high-speed USB or Ethernet. Receive
  only.

Why it matters here: gbagate will use the S3's 2.4 GHz radio for backward compatibility
with the Game Boy Advance Wireless Adapter (AGB-015). Its plan
([gbagate `doc/RFU-RF.md`](https://github.com/HelaFaye/gbagate/blob/main/doc/RFU-RF.md))
starts from esp-sdr's S3 snapshots and esp-sdr-zephyr's DAC path:
- the AGB-015's MC13190 sends AM at 2.432 GHz, 60% deep, with Manchester data at
  4-6 Mbit/s;
- its host-tested baseband (`src/rfu_rf.c`) recovers the bits from CAP20 captures;
- `tools/rfu_capture.py` drives esp-sdr over serial.

The emulator can run that chain end to end, before anyone has an original adapter on a
bench.

### The registers (S3)

| Block | Register | What the model does |
|---|---|---|
| Dump engine | `DUMP_CTRL_REG` 0x60033d5c: run, trigger, done, circular, 16 or 40 MS/s, count | A one-shot capture writes `count` words at the selected rate (80, 40, 16 MS/s) into the owned bank, taking the virtual time it takes on the chip, then sets DONE; circular mode writes round a 16,384-word ring |
| | `DUMP_WRITE_INDEX_REG` 0x60033d60 | Words written; the live index in circular mode |
| | `DUMP_DAC_TRIG_REG` 0x60033d64: run, trigger (pulse: one pass; held: loop), done, 80 or 40 MS/s, count | Playback: the owned bank's words go to the air at the tuned frequency, if the front end is forced to transmit |
| | `DUMP_CONFIG_REG` 0x60033d90: four lane selectors | 0x000c2040 (sources 0-3) gives receive I/Q; any other selection gives zeros, logged |
| SRAM ownership | `SENSITIVE_INTERNAL_SRAM_USAGE_3_REG` 0x600c101c: bank n (0x3fcb0000 + n x 64 KiB) to the engine | While the engine owns a bank, CPU reads return garbage and writes are lost, as on the chip (a driver that forgets to hand a bank back fails here too). Bank 3 holds ROM data: handing it over is logged as a guest error |
| Front end | `FE_TX_CTRL_REG` 0x60006000: FE_FORCE_TXON | Without it the DAC sends nothing (on the chip: a spur near -6 MHz) |
| Tuning | Analog I2C block 0x63, regs 3-5 (the RF PLL's fractional-N divider), loaded by reg 0 = 0x17 | f = 0.75 x f_xtal x (32 + r3 + r4/2^8 + r5/2^16). The S3 has no analog-I2C master model yet: it decodes the master's transactions (base 0x6000e000) as the C5 and C6 models in this tree do |
| Gain | AGC force (0x6001c02c), the gain index in each word's bits 27:20 | The gain index scales the received signal and is written back in each word |

A captured word: I (10-bit signed, bits 9:0), Q (19:10), gain index (27:20).

### The air

`radio/airhub.py` already carries LoRa packets between QEMUs, with links and path loss.
An I/Q medium joins it:

- **Transmitters:** a QEMU's DAC playback, or a host-side scene: tones, noise, and
  scripted bursts (an AGB-015-style AM/Manchester burst at 2.432 GHz, a Wi-Fi beacon, a
  Bluetooth packet), each placed in virtual time.
- **Receivers:** each capture asks the hub for the samples at its tuned frequency, rate
  and window. The hub mixes what's on the air into that band: frequency offset,
  attenuation per link, the receiver's filter and gain, its noise floor, the ADC's 10
  bits and clipping.
- **Time:** samples are stamped in virtual time. Each QEMU stays within a window of the
  hub's clock, as the LoRa hub's time on air does. A capture is deterministic given the
  scene and a seed, so a test can say what bits it expects.

### Steps

| Step | What | Done when |
|---|---|---|
| SDR-0 | The S3 dump engine's receive side, the bank it writes, tuning by the analog I2C master, a built-in scene (`-global driver=esp32s3.sdr,property=scene,value=...`: tones, noise, AM bursts) | **Done** (patch 0028): `esp32s3-sdr-test`; ESPARGOS esp-sdr's S3 firmware (3ab3b65, ESP-IDF 5.5) answers `SYNC`, `INFO` and `LIMITS?`, tunes to 2437, 2432 and 1900 MHz exactly, and its `CAP20`/`CAP16` show each tone at its offset and level at 80, 40 and 16 MS/s. Its check goes with gbagate's RF work (SDR-1), per [testing your own firmware](testing.md#testing-your-own-firmware). Left for later: manual gain (esp-sdr checks the front end's readback of a forced gain, not modelled), the CPU's loss of an owned bank |
| SDR-1 | gbagate's RF-0/RF-1 chain on it | gbagate's `tools/rfu_capture.py` captures from the emulated esp-sdr over the emulated serial port, and `rfu_rf_analyze` recovers the bits of a synthetic AGB-015 burst at 80 and 40 MS/s, from 4 to 6 Mbit/s and 50 to 88% depth. This is gbagate's own synthetic test, run through the real firmware and the emulated radio instead of a pty |
| SDR-1a | A channel on the scene's sources (fading, echoes), so gbagate's decoder is tested against a believable 2.4 GHz signal | **Done** (patch 0040, after circuitRF's channel models): `fade=rayleigh|rician` with a Doppler spread and up to four echoes per source; `esp32s3-sdr-test`. Next: SDR-1's rfu_rf_analyze run under fading and echoes, to find where its bit recovery breaks |
| SDR-2 | The air hub's I/Q medium: two or more QEMUs, path loss, a host-side scene | Two esp-sdr QEMUs capture the same scripted burst; the closer one's is stronger by the link's loss |
| SDR-3 | Transmit: `DUMP_DAC_TRIG_REG`, FE_FORCE_TXON, playback into the air (one pass and looped) | One QEMU plays a waveform (esp-sdr-zephyr's TX, or a minimal ESP-IDF app with the same register sequence) and another captures it: the waveform comes back at the tuned offset, delayed by the air's latency only |
| SDR-4 | Continuous capture: circular mode, the write index, banks handed back and forth while it runs | esp-sdr's S3 continuous spectra and I/Q stream (USB Serial/JTAG), with the marker checks reporting no gaps at the emulated rate |
| SDR-5 | gbagate's RFU over RF, once gbagate has it: two gbagate nodes, and gbagate against an emulated AGB-015 (a host-side model of the adapter's waveform, built from gbagate's captures as RF-0 brings them) | Two gbagate QEMUs exchange RFU traffic over the emulated radio; then against the adapter model. Framing and TDMA follow gbagate's RF-3 findings |

Not planned yet:
- **SoapyESPSDR**: it needs the ESP32-S31, which Espressif's QEMU doesn't have. Its host
  tests could run against a stand-in streaming server; that tests the driver, not the
  emulation.
- **esp-sdr-zephyr's USB apps on the S3** (multiapp shell, osmosdr): they use the S3's
  USB OTG controller, which isn't emulated. Its serial apps (`osmosdr_serial`) are the
  way in.

### A shared 2.4 GHz air for Wi-Fi frames

gbagate's working Wireless Adapter path today is ESP-NOW between gbagate units. The Wi-Fi
model (patches 0019, 0020) gives one S3 an access point bridged to QEMU's network, but
two S3s can't hear each other's frames. The same air hub can carry 802.11 frames between
QEMUs: per channel, with the links' loss (a frame below sensitivity is lost), and
broadcast and action frames as ESP-NOW sends them. Then two gbagate nodes run their RFU
peer path over emulated ESP-NOW, and the SDR medium can show Wi-Fi traffic as a
receiver sees it.

## 4. GPIO waveforms and the logic analyzer

Every feature that drives a pin should put the chip's waveform on it, edge for edge, and
a real logic analyzer is the reference. The built-in analyzer (patch 0029, [`la/`](../la/README.md))
records pads in virtual time; PulseView opens its captures.

### What reaches the pins today

| Feature | On the pins | Next |
|---|---|---|
| GPIO out (OUT, W1TS/W1TC), open drain, pulls, external drives | Yes, at the write's virtual time | CPU timing: `-icount`, fitted (below) |
| GP-SPI chip selects, LCD_CAM CS and D/C | Yes | |
| GP-SPI SCLK, MOSI (MISO in) | Yes (0038), while the analyzer records them: per bit at the SPI clock in the configured mode; CS until TRANS_DONE | MISO and quad lines; bytes still move on the bus at the start |
| I2C SCL/SDA | Yes (0039), while the analyzer records them: start, bits, the device's ACKs and data, stop at the timing registers' cycles | Clock stretching by a device; the real board's numbers |
| UART TX (RX in) | TX: yes (0035), at the dividers' bit time; TX_DONE waits for the last stop bit | RX from a pin; TX_IDLE_NUM's gap |
| LEDC | Yes (0037): PWM from the timer's clock, divider and resolution, HPOINT, DUTY and its fraction; fades and their interrupts | Periods under 100 ns; the real board's numbers |
| RMT | TX: yes (0036), each symbol's levels at the group and channel clocks' tick; idle level, TX_STOP | The carrier; RX from a pin |
| Button and encoder inputs | Yes (edges 2 ms apart, settable) | |

Each becomes waveform-accurate with a qtest that checks its edges in a VCD.

### Validating against the real SuperMini (PulseView, 10 channels, 12 MHz)

At 12 MHz (a cheap FX2 analyzer's top rate on 10 channels) a sample is 83 ns: signals up
to about 2 MHz are measurable; edge times are
known to one sample.

1. **A test firmware** ([`firmware/gpio-validate`](../firmware/gpio-validate/README.md),
   a minimal ESP-IDF app of this repo's, like `wifi-start`): segments, each started by a sync pulse on D0 (GPIO1):
   GPIO pulses timed by `esp_rom_delay_us` (1, 10, 100, 1000 us); a CPU-speed toggle
   burst; GPIO interrupt latency (an input-output pin reads its own output, no jumper; the
   ISR copies it to another pin); LEDC at 1 kHz/50 %, 10 kHz/25 %, 100 kHz; RMT WS2812 frames; UART1 TX at
   115200 and 1 Mbaud; SPI mode 0 at 1 and 4 MHz (SCLK, MOSI, CS); I2C at 100 and 400 kHz
   with board pull-ups; a pin's pulls and open drain.
2. **Channels**: D0 sync on GPIO1, D1-D9 on GPIO2-10 (the SuperMini's header pins; check
   your board's silkscreen). The same map in the emulator: `la-pins` 0x7fe.
3. **Real capture**: flash the board, PulseView at 12 MHz for 2 s (an FX2 analyzer's top
   rate on 10 channels; a pass a second, so one whole pass is always in it), File > Save as
   `real.sr`. At 12 MHz the CPU burst and the 4 MHz SPI clock are under two samples:
   `compare` marks them unresolved.
4. **Emulated capture**: the same image in QEMU with the analyzer (and `-icount`), then
   `la.py sr ... --map GPIO1=D0,...`.
5. **Compare**: `la.py compare real.sr emu.vcd --map D0=GPIO1,... --sync D0`; and sigrok's
   decoders on both (`sigrok-cli -P uart`, `spi`, `i2c`) for the content.
6. **Correct**: `la.py fit` per segment gives emulated = slope x real + offset:
   - peripheral-timed edges (LEDC, RMT, UART, SPI, I2C): slope 1 within the crystal's
     tolerance and offset under a sample; anything else is a model bug, fixed and
     pinned with a qtest built from the real capture's numbers;
   - delays (`esp_rom_delay_us`): slope 1 against the emulated CCOUNT;
   - CPU-timed edges: the slope gives the ns per instruction to run with (`--icount`
     prints the `-icount shift`); fixed offsets (interrupt latency, cache misses)
     become modelled latencies.
   The real captures are kept as reference data, and CI runs compare against them, so
   a correction stays corrected.

**The pins' analog side.** Edges a pull resistor makes are hundreds of ns slower than driven
ones; the GPIO model records each pin's drive and pull (`la-drive`, 0041) and
[`la/pinsim.py`](../la/README.md#the-pins-analog-side-pinsimpy) moves those edges to where the
pin's RC network crosses the analyzer's threshold before comparing. Its board values
(capacitance, threshold, pull resistance) are estimates until `fit`'s offsets on the
pulled edges pin them down.

Acceptance: peripheral-timed edges within one sample (83 ns at 12 MHz) plus 50 ppm; delays within
1 %; decoded content identical.

### Findings so far (emulated side)

- **CCOUNT ran at 40 MHz** whatever the CPU clock: with `-icount 2`, every
  `esp_rom_delay_us()` took 6 times its time at 240 MHz (1 ms took 6 ms, the 5 us sync
  pulse 30 us). Patch 0032 sets the cores' clock from SYSCLK_CONF and CPU_PER_CONF; the
  same capture now gives 1.19, 10.19, 100.19 and 1000.24 us (the 0.19 us is
  `gpio_set_level()`'s call, to check against the real board) and a 5.19 us sync.
- **Interrupt latency** (GPIO4 to the ISR's GPIO5): about 1 us with `-icount 2`.
- **The toggle burst's** shortest edge is 12 ns (3 instructions at 4 ns); the real board's
  GPIO writes go through the APB and will be slower: the first number `fit` should give.
- **0032's PLL_FREQ_SEL was inverted** (the model's constants, 0 for 480 MHz): Arduino 3.3
  read back an impossible 240 MHz on a 320 MHz PLL and aborted at boot. 0034 fixed it.
- **UART1 TX** (segment 6) now reaches GPIO8: `55 55 48 69` at 115200 (8.68 us bits) and at
  1 Mbaud (1.00 us), decoded from the emulated capture.
- **RMT** (segment 5) now reaches GPIO7: the WS2812 frame decodes to `0x123456`, highs
  400 and 800 ns, 1.3 us a bit. The model's tick had ignored the group clock divider: ESP-IDF's
  10 MHz resolution ran 8 times fast (0036).
- **LEDC** (segment 4) now reaches GPIO6: 10 kHz at 25 % (25/75 us), 100 kHz at 50 % (5/5 us)
  and 1 kHz at 50 % (500/500 us). The 100 kHz part lasts about 730 us, not the 200 asked for:
  the PWM runs on while the driver reconfigures for the next setting (to compare with the
  board).
- **SPI** (segment 7): CS on GPIO8 was a zero-width pulse; it now stays low for the
  transaction (18 us at 1 MHz: 16 bits and a setup and hold cycle). SCLK (GPIO9) and MOSI
  (GPIO10) carry `a5 3c` at 1 MHz and 4 MHz, mode 0.
- **I2C** (segment 8): START, `a0` NACKed (no device at 0x50), STOP at 100 kHz (10 us a bit)
  and 400 kHz (2.5 us) on GPIO9/GPIO10.
- **Edges land on the `-icount` grid**: with `shift=2` virtual time moves in 4 ns
  instruction steps, so a 125 ns half period comes out as 124/124/124/128 and the UART's
  8680.6 ns bits as 8680/8681. Averages are exact; single edges are within 2^shift ns.
- **Run with `-icount shift=N,sleep=off`** for waveforms. With the default `sleep=on`, idle
  virtual time follows the host clock: a model's timer wakes tens of us late and its edges
  come out late and bunched (UART bits 24 us apart instead of 8.68). `capture.py --icount`
  passes `sleep=off`.
