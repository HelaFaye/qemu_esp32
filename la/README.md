# Logic analyzer

The emulated S3's GPIO model records pad levels (patch 0029):

    -global driver=esp32s3.gpio,property=la-file,value=run.vcd
    -global driver=esp32s3.gpio,property=la-pins,value=0x3ffe      (pins 1-13; default all)
    -global driver=esp32s3.gpio,property=la-drive,value=on         (each pin's drive and pull too)

or at run time: `qom-set /machine/soc/gpio la-file run.vcd` starts, `""` stops (`la-pins`
and `la-drive` apply from the next recording that opens). The file is buffered and
completed when QEMU exits in order (`Node.stop()`, SIGTERM); a SIGKILL loses what's
still buffered. The VCD
has a wire per pin (GPIOn), virtual time in ns. PulseView: File > Import > Value Change
Dump. Or convert it to PulseView's own format, sampled like your analyzer:

    la/la.py sr run.vcd run.sr --rate 12e6 --map GPIO1=D0,GPIO2=D1,...

`la.py compare` and `la.py fit` set a real capture (PulseView: File > Save, `.sr`)
against an emulated one (best its exact `.vcd`: they sample it at the real analyzer's
`--rate` first). Both find the sync pulses (`--sync-width`, default 4-50 us), group them
into passes, use the last whole pass of each capture, and work segment by segment from
each segment's own sync pulse; `compare` marks pulses under two samples `unresolved`, and
`fit` gives each slope's uncertainty from the sampling. `--window START:END` (seconds) cuts
a capture for `sr` and `edges`. See [the plan](../docs/plan.md#4-gpio-waveforms-and-the-logic-analyzer)
and [gpio-validate](../firmware/gpio-validate/README.md). Tests: `python3 -m pytest la/`
(CI: Espressif QEMU patches).

## The pins' analog side (pinsim.py)

The emulator's edges are ideal: a pin is 0 or 1 at an instant. A real analyzer sees a
voltage cross its input threshold, and when only a pull resistor holds a pin (open drain
released, I2C on the internal pull-ups, a pin handed back to `gpio_reset_pin()`), that is
hundreds of ns later: 45 kOhm x 15 pF takes about 370 ns to reach 1.4 V, four samples at
12 MHz. With `la-drive` (patch 0041) the VCD also has `GPIOn.oe` (1 while something drives
the pad) and `GPIOn.pull` (1 up, 0 down, z none), and `sr`, `compare` and `fit` first move
each edge to where the pin's voltage crosses the threshold: between two changes the pin is
a Thevenin source charging its capacitance, so the crossing has a closed form.

The board and analyzer are `--board board.json` (default: `pinsim.DEFAULTS`, each value
labelled with where it came from; all are estimates until a real capture fits them):

```json
{"c_pin": 15e-12, "threshold": 1.4, "hysteresis": 0.0, "r_pull_internal": 45e3,
 "r_drive": 40.0, "pins": {"GPIO9": {"r_up": 4700}, "GPIO10": {"r_up": 4700}}}
```

Several files merge, pin by pin (`--board mine.json,traces.json`); `c_trace`, a pin's board
trace, comes from [kicad/rfcheck.py](../kicad/README.md#the-traces-with-circuitrf-optional)
`--board-json` (quasi-static), or with `delay_s`, the trace's one-way delay added to every
edge after the first, from [kicad/emsim.py](../kicad/README.md#the-nets-in-openems-emsimpy-optional)
`--board-json` (openEMS: the net's effective line, pads included). `--board none` keeps the ideal edges. A VCD without drive wires is used as recorded. The
picture of a pin (a source behind an output resistance, pull resistors, an input threshold
with hysteresis) follows how [BetterSPICE](https://github.com/arwidcool/BetterSPICE) models
an MCU's GPIO; this is a separate implementation and contains none of its code (its licence,
AGPL-3.0 with the Commons Clause, rules that out).
