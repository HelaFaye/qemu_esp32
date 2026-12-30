# Boards from KiCad

`kiboard.py` reads a KiCad design and writes the QEMU board for it: the ESP32-S3, the
parts this emulation has models for, and how they're wired. The design is either the
board file (`.kicad_pcb`: every pad carries its net and, when it came from a schematic,
its pin's name) or a netlist (`kicad-cli sch export netlist`).

```sh
kicad/kiboard.py my-board.kicad_pcb               # what it found, and the QEMU arguments
kicad/kiboard.py my-board.net --python board.py   # a function for firmware/boards.py
```

```python
node = boot("kicad:my-board.kicad_pcb", "flash.bin", "run", sd="card.img")
```

What it does:
- **The chip.** An ESP32-S3 (module or chip) by its value, symbol or footprint; its GPIOs
  by pin name (`IO10`, `GPIO10`, `RXD0`). A WROOM-1 placed without a schematic: by pad,
  from Espressif's pin table. Other ESP32s are reported (the C3 and classic ESP32 have
  QEMU machines but not these board models; the C5, C6, H2, P4 none).
- **Parts.** The displays (ILI9341, ILI9488, ST7789, ST7735, ST7796, GC9A01), touch
  (XPT2046, GT911, CST816, FT6336), SX1262/1261/1268 and modules built on them (E22,
  RA-01S, ...), SD sockets, MCP23017, SSD1306/SH1106, and push buttons to ground. Their
  pins matched by name; a part with no pin names, by its datasheet pinout (MCP23017,
  XPT2046, microSD); a display module on a plain header, by its nets' names (`LCD_CS`,
  `TFT_DC`).
- **Buses.** Parts sharing a clock (SPI) or SDA (I2C) net share a bus, each bus the next
  of the S3's (SPI2, SPI3; I2C0, I2C1). An MCP23017's address from where its A0-A2 go.
- **Lines.** Chip selects, D/C, backlight, BUSY, DIO1, interrupts: linked to the GPIO their
  net reaches, open-drain with a pull-up where the part's line is open-drain.
- **What it can't do, it says.** A chip select or reset that reaches no GPIO, an I2C bus
  without pull-ups, an active-high button, a third SPI bus, parts it doesn't know.

`fixtures/make_carrier.py` builds a test design with KiCad's own `pcbnew` API (gbagate's
touch carrier, with and without pin names); `test_kiboard.py` checks kiboard reads it
back to the hand-written board in `firmware/boards.py`, and that QEMU starts with it.

## The traces, with circuitRF (optional)

`rfcheck.py` puts a board through [circuitRF](https://github.com/potatobeanradio/circuitRF)'s
impedance analysis and layout review (its command line: install a release, or `--circuitrf
PATH`, or `$CIRCUITRF`) and gives the results by KiCad net:

```sh
kicad/rfcheck.py my-board.kicad_pcb [--target 50] [--max-freq 2.5GHz] [--json out.json]
```

Per trace: Z0 (min, average, max) over its length from quasi-static cross-sections of the
board's stackup, its line type, and what's wrong (out of band, a broken return path, no
copper under it); then the review's checks that ran and their findings. It needs the
board's stackup (KiCad: Board Setup > Physical Stackup), and refuses without one. Some of
circuitRF's checks need what a .kicad_pcb doesn't say (which layer is the ground plane,
the outline's function); they're listed as not run, with circuitRF's reason. Tests
(`test_rfcheck.py`) run on saved reports without circuitRF, and against it when installed.

Each trace also gets its capacitance, C = length sqrt(eps_eff) / (c Z0), eps_eff from the
stackup's dielectric beside it (Hammerstad's microstrip formula; eps_r, an upper bound, for
other line types). For the logic analyzer's pin model, name the nets on the chip's pins:

```sh
kicad/rfcheck.py my-board.kicad_pcb --pins GPIO9=SDA,GPIO10=SCL --board-json traces.json
la/la.py compare real.sr emulated.vcd ... --board my-board.json,traces.json
```

`traces.json` holds each pin's `c_trace`, which [pinsim](../la/README.md#the-pins-analog-side-pinsimpy)
adds to the pad, wire and analyzer capacitance. A few cm of trace is a pF or two; the jumper
wire and the analyzer's input usually weigh more.

## The nets in openEMS (emsim.py, optional)

`emsim.py` builds a two-layer board's copper (tracks, pads, vias and KiCad's filled zones)
over its stackup as an [openEMS](https://github.com/thliebig/openEMS-Project) FDTD model and
solves a few chosen nets, each between two pads:

```sh
kicad/emsim.py board.kicad_pcb --net SP2_CLK=J1.4,J2.4 --net SP2_CS=J1.7,J2.7 \
    --ground GND --geometry geometry.json          # the ports only: no openEMS
kicad/emsim.py board.kicad_pcb --net ... --ground GND --res 0.15 --fmax 4e9 \
    --out result.json --pins GPIO9=SP2_CLK --board-json lines.json
kicad/emsim.py board.kicad_pcb --net ... --ground GND --result result.json ...   (reduce again)
kicad/emsim.py board.kicad_pcb --net ... --ground GND --merge a.json b.json --out all.json
```

- **Ports.** A 50 ohm lumped port at each pad, to the nearest reference copper (`--ground`,
  one net or several) on the pad's layer, along x or y, the shortest way that crosses no
  other net's copper. A port longer than the pour's clearance (to a far pour, across a
  finger's length) adds about 1 nH/mm, which ends up in the net's effective values.
- **What is modelled.** Only the chosen nets and the reference copper: other nets (a
  supply held by decoupling capacitors that are not modelled) would be floating islands
  ringing for tens of ns; they're listed under `nets_not_modelled`. Copper is zero-thickness
  PEC at each layer's height, the dielectric lossless by default. `--dielectric-loss
  conductivity` models tan delta as a constant conductivity (exact at fmax / 2), which
  is also a DC leakage path between nets on opposite faces: below tan delta x fmax / 2
  it sets a floor under their coupling (10 dB at 10 MHz on the SP2 daughterboard). Above
  100 MHz the two agree within 0.4 dB there.
- **The solve.** One run per net, its first port excited (Gaussian, 0 to `--fmax`), every
  port loaded. A run stops when its energy has fallen `--end-db` (default -50 dB) or at
  `--max-steps` (600 k; the timing record says when). A board can ring slowly, and a run
  stopped early leaves that ringing in the record and raises the low-frequency coupling:
  on the SP2 daughterboard -25 dB was 5-7 dB high below 50 MHz, while -50 dB agrees with
  -75 dB within 0.6 dB. A -50 dB run is about 2.6 times as long as a -25 dB one.
- **The reduction.** Per net: S11 and S21 at 200 MHz, 500 MHz and 1 GHz, near- and far-end
  coupling to each other net, and the net as a uniform line, Z0 and one-way delay td,
  inverted from S11 and S21 over 200 MHz-1.5 GHz (`line_params`, checked on a closed-form
  line in `test_emsim.py`). Pads and port inductance are folded in: they're effective
  values. `--board-json` writes td as `delay_s` and td / Z0 as `c_trace` for la/pinsim.py.
- **Timing and split planning.** Each run records openEMS's own statistics
  (`openEMS_stats.txt`, from `dump_statistics`): cells, steps, solver seconds, MCells/s, the engine, plus `EMSIM_DEVICE` (a device name of your choosing; no
  host name is recorded) and `EMSIM_ALONGSIDE` (the devices solving at the same time).
  `kicad/emsplan.py profile` turns runs into per-device speeds, alone and alongside each
  other device. `kicad/emsplan.py plan` simulates every assignment of nets to devices, each
  device's speed following which others are busy, and recommends a split only when it beats
  the fastest single device by more than `--noise` (default 10%). An unmeasured pairing is
  refused unless `--assume-independent`. On a Ryzen 7 7730U APU the AVX2 engine and the
  integrated GPU share the memory bus: together they were 9% slower than AVX2 alone, which
  `test_emsplan.py` reproduces.
- **Splitting a solve.** Every net's run is independent, so several processes can solve one
  model at once, each with `--excite` naming its nets and its own engine (`OPENEMS_ENGINE`,
  for example `cpu` for the AVX2 engine in one process and `gpu` in another). `--merge`
  joins their results: inputs, settings and ports must match, each net may come from one
  result only, and each run records the engine that solved it.

The openEMS modules come from openEMS-Project's `update_openEMS.sh PREFIX --python
--disable-GUI` (Python modules in `PREFIX/venv`; set `LD_LIBRARY_PATH=PREFIX/lib`). A solve is
12-14 min per net to -25 dB (1.6 M cells at 0.15 mm on a 37 x 19 mm board, 80-86 k
steps, 140-180 MCells/s on four cores; 2.5-3 min at 870-970 MCells/s on a 4-core cloud
container). To the -50 dB default that board takes about 230 k steps: about 4 min per
net in the cloud container with `OPENEMS_ENGINE=cpu` (docs/progress.md, 2026-12-30). openEMS's `Unused primitive (type: Polygon)` warnings
are a via's pad lying wholly inside a pad or pour of the same copper at the same priority:
harmless. Near-end coupling should come out the same driven from either net (S_ij = S_ji); a
port that crosses a finger or ends on floating copper shows as a large S21 loss instead.
Its results are derived values for that geometry, stackup and port choice, not
measurements; CI runs `test_emsim.py` only, which needs no openEMS.

## Coupling to bus-noise rates (noiserate.py)

`noiserate.py` takes an `emsim.py --out` result (it keeps the raw S-parameters) and gives,
per victim net and aggressor, the voltage the aggressor's edge couples in, against the
receiver's noise margin; then, only from rates you give it, the emulator's bit-error rate:

```sh
kicad/noiserate.py result.json --swing 3.3 --rise 2e-9 --margin 0.8          # margins only
kicad/noiserate.py result.json --swing 3.3 --rise 2e-9 --margin 0.8 \
    --receiver SP2_MISO=far --edges SP2_CLK=40e6 --window 5e-9 --device SP2_MISO=sd
```

- **The edge.** A raised-cosine edge of `--swing` volts and `--rise` (10-90 %), launched as
  the incident wave at the aggressor's driven end. Its spectrum falls as 1/f^3. An edge
  shorter than 8 / fmax (0.77 ns 10-90 at 5 GHz) is refused; at that limit the
  band-truncation error is under 0.1 % of the peak on the worst case, a differentiating
  coupling.
- **The waveform.** Per victim end: the inverse transform (plain-Python FFT, zero-padded to
  about 10 ps) of the solved transfer times the edge spectrum, integrated
  trapezoidally. S(0) = 0: no DC path between nets.
- **The margin.** Peak |coupled voltage| at each end, `--margin` (datasheet VIL - VOL or
  VOH - VIH; it is not looked up), the ratio, and the time spent beyond it.
- **The rate**, only with `--edges` (aggressor edges a second, both directions) and
  `--window` (the receiver's sampling window). Edges are taken as random arrivals, so a
  window is hit with probability 1 - exp(-edges x (t_over + window)); aggressors combine
  as independent. For I2C the address ACK is one bit, so nack = ber. `--device NET=DEV`
  prints the `boards.bus_noise()` call.
- **What it can't know, and says** (in every result's `caveats`): the solve's ports are
  50 ohm loads with only each net's first end driven, so a real CMOS driver into a
  high-impedance input couples differently; an aggressor locked to the victim's clock is
  not random. Results are derived values, not measurements.

Tests (`test_noiserate.py`, no openEMS) check the transform on closed-form couplings: a
differentiator S = j 2 pi f tau peaks at tau x the edge's slope within 0.1 %, at the band
limit too; a delay shifts the peak by exactly that delay; an irregular grid is
interpolated; and the margin, rate and command line.

## Firmware under stress, from KiCad (stressrun.py and the plugin)

`stressrun.py` boots a firmware image on a board read from the design, adds a stress
profile's noise, watches the serial log and gives a verdict with its reasons:

```sh
kicad/stressrun.py board.kicad_pcb flash.bin profile.json --json result.json
```

```json
{"duration_s": 20,
 "expect": ["app_main started"],
 "fail": ["SD error"],
 "no_reboot": true,
 "bus_noise": [{"devices": ["u2"], "ber": 1e-6, "nack": 0, "burst": 1}],
 "pin_glitch": [{"pin": 3, "rate": 5, "width_us": 1}],
 "noiserate": {"file": "rates.json", "devices": {"SP2_MISO": "sd"}},
 "screens_at_s": [5]}
```

- **Fails** if a `fail` pattern appears in the serial log (a panic, an abort, an assert and
  a watchdog trigger are always checked), if an `expect` line never appears, or if QEMU
  ends early (with `no_reboot`, a reset ends it).
- **Noise.** Device names are the ids kiboard gives the board's parts, usually their
  reference designators (`u2`, `j1`); an unknown one is refused before booting, with the
  board's list. `noiserate` takes each victim net's ber and nack from a
  `noiserate.py --json` result. The result lists the devices, the noise applied and the
  injected-error counters.
- **Screens.** Every display on the board (ILI9341/9488, ST7789/7735/7796, GC9A01,
  SSD1306, SH1106) is captured at the end of the run and at each `screens_at_s`. Each is
  saved as a PNG in the work directory, written by stressrun itself with no Pillow, with
  its size and colour count; a screen of one colour is reported as blank.
- The verdict is about that emulated run only, not a measurement of the board.

**The KiCad plugin** (`kicad/plugin/qemu_esp32_stress/`) puts this in the PCB editor:
Tools > External Plugins > qemu_esp32: run firmware under stress (also a toolbar button).

- **What it does.** It asks for the image and the profile, runs `stressrun.py` on the
  saved board file in a separate Python (KiCad's own needs none of this repository's
  dependencies), and shows the verdict, noise, counters, kiboard's report and the serial
  log's tail, with each captured screen as an image under the text. A small OLED is
  enlarged by a whole factor, a large panel shrunk to 320 px.
- **Settings.** The last choices are kept beside the board in
  `<board>.kicad_pcb.qemu-stress.json`. Its `python` picks the interpreter, and its `env`
  adds variables such as `QEMU_XTENSA` and `QEMU_BIOS`, which a desktop-launched KiCad
  usually lacks.
- **Install.** Link the directory into KiCad's plugin folder, for example
  `ln -s "$PWD/kicad/plugin/qemu_esp32_stress" ~/.local/share/kicad/<version>/scripting/plugins/`,
  then Tools > External Plugins > Refresh Plugins. If the checkout is elsewhere, set
  `QEMU_ESP32_ROOT`.
- **Interface.** It uses KiCad's SWIG `pcbnew.ActionPlugin` interface. KiCad is moving
  plugins to its IPC API, so a later KiCad may need a port; the logic in `core.py` has no
  KiCad dependency.

Tests: `test_stressrun.py` (profiles, noise from noiserate, unknown devices, the verdict,
and a real run of the fixture board in QEMU, skipped without it) and
`test_stress_plugin.py` (core.py, and that the action registers inside KiCad, with
stand-in pcbnew and wx modules). The plugin's dialogs have not been run in a real KiCad
here.
