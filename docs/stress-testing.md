# Stress-testing a design before it's hardware

The aim: put a design's firmware and its hardware choices under realistic bad conditions
(weak and crowded radio, interference, brown-outs, glitches) before ordering a PCB,
buying parts or wiring a breadboard. Every condition is optional: a board runs clean by
default, and a test adds the stress it wants.

Each section says what exists (marked **exists**, with where it is) and what's next.
The [summary](#status) at the end lists both. How to use what exists:
[`faults/`](../faults/README.md) (glitches, power, bus errors), [`radio/`](../radio/README.md)
(radio environments), [`kicad/`](../kicad/README.md) (boards from KiCad).

## What an emulator can and can't tell you

QEMU runs the firmware instruction by instruction against models of the chip and its
parts. It has no voltages, currents, fields or analog circuits. So every stress here is
modeled by its **effect on what the firmware sees**: a packet that arrives corrupted or
not at all, a bit flipped on a bus, a register that reads wrong, a reset, an instruction
that didn't execute. Those effects, and their rates and timing, come from datasheets,
published measurements, and (where you have them) your own; each model says where its
numbers come from.

This finds the firmware's weaknesses: what it does with a CRC error, a NACK, a
display that stops answering, a brown-out halfway through a flash write, a skipped
branch in a security check. It doesn't predict whether a particular layout passes an
EMC test; that needs field simulation or a lab. The KiCad integration below narrows the
gap by taking the stress's parameters from the actual board.

## 1. Radio environments

Radios in different QEMUs already share an air **(exists: `radio/airhub.py`)**, with per-
link RSSI, SNR, loss and corruption set by hand, and collisions decided in each radio
(capture by 6 dB) **(exists: patch 0006)**.

- **Positions and path loss (exists: `radio/environment.py`).** Nodes placed in 3D (the
  hub's JSON, `environment.nodes`), RSSI from transmit power, antenna gains and a
  log-distance path-loss model (free space at 1 m, an exponent for the terrain, log-normal
  shadowing). SNR against the thermal noise floor for the bandwidth plus the receiver's
  noise figure; packets below the demodulator's SNR limit for their spreading factor (SF7
  -7.5 dB to SF12 -20 dB, Semtech) are lost, and some just above it arrive corrupted.
- **Interferers (exists).** In-band transmitters with a position, power, frequency,
  bandwidth and duty cycle raise the noise at receivers near them.

Next:
- **Moving nodes.** Positions as functions of time, so a test can walk a node out of range
  and back, and watch a mesh reroute.
- **Interferers that are packets.** Today an interferer raises the noise; next, its
  transmissions are packets on the air, seen by CAD and colliding with real ones, so
  listen-before-talk and retries are exercised.
- **Bluetooth and Wi-Fi.** The same environment for vbt's virtual link (latency and loss
  from distance and interference) and for Wi-Fi, whose frames now pass through an access
  point in QEMU (patch 0019): loss, delay and signal strength per frame there.
- **Replays.** Record the air (every packet, its time, strength and fate) and replay it, so
  a failure seen once can be run again exactly.

## 2. Electromagnetic interference (EMI)

What noise does to a digital design shows up as errors on its wires:
- **Bus errors (exists: patch 0012, `boards.bus_noise`, `Node.noise`).** Bit flips on
  SPI and I2C transfers at a rate per bit (or in bursts), and lost I2C ACKs, on the
  parts you name, changed at run time and counted. `faults/bus_demo.py` runs ESP-IDF's
  I2C master driver through it (in CI): every lost ACK comes back as an error, the
  driver keeps going and is clean again when the noise stops, and wrong data comes back
  as success (I2C has no CRC: only a check in the firmware catches it). Next: stuck-low
  SDA (bus recovery), UART framing and parity errors, SD CRC errors.
- **Pin glitches (exists: patch 0012, `boards.pin_glitch`, `Node.glitch`).** Short
  pulses pulling an input low (a button bouncing, a long wire picking up noise), at
  random or on demand: spurious edge interrupts, wrong reads.
- **Sources with timing.** Noise tied to events: a motor starting, the radio transmitting
  (the S3's own LoRa TX coupling into its SPI bus), a switching regulator's frequency.
- With a board from KiCad (5), the rates can follow the routing: a long, unshielded line
  or one running alongside the radio's feed gets more errors than a short, guarded one
  **(exists: `kicad/noiserate.py`)**: the coupled voltage from an `emsim.py` solve against
  the receiver's noise margin, then a rate from the aggressor's edge rate and the
  receiver's sampling window, both given, never assumed.

## 3. Voltage fault injection (VFI)

A supply that dips or glitches does three things to a chip, all modeled as effects:
- **Brown-out and power cuts (exists: patch 0010, `Node.set_vdd`/`brownout`/
  `power_cut`).** The S3's supply is a number a test sets: below the brown-out
  detector's threshold its interrupt fires (ESP-IDF reports it and restarts, again while
  the supply stays low) or, if the firmware asked for it, the chip resets with the
  brown-out cause; with no supply the chip stops, and its return is a power-on reset.
  Dips go by time, or at a code address with the injector ("as the flash write
  starts"). `faults/power_demo.py` cuts and dips power under an NVS counter committed
  every 10 ms and checks it comes back with the right reset reason and nothing
  committed lost (in CI). Next: the threshold the firmware writes over the analog I2C
  bus (a property for now), flash power-down during the dip (CLOSE_FLASH_ENA), and cuts
  in the middle of a flash program or erase rather than at its start.
- **Glitches (exists: `faults/`).** A dip too short for a reset makes instructions
  misbehave: one skipped, a load returning the wrong value, a compare going the wrong
  way. Injected at an instruction address (and its N-th execution) through QEMU's GDB
  stub, so any board and firmware can be glitched unchanged: `faults/inject.py` (skip,
  flip or set a register after an instruction, flip or set memory, reset) and
  `faults/campaign.py`, which faults every instruction of the functions you name and
  sorts the outcomes (bypass, no effect, crash, hang). This is how secure-boot checks,
  PIN checks and length checks are attacked; the demo (`faults/target`, `faults/demo.py`,
  run in CI) shows a plain PIN check bypassed by 4 different single skips and a hardened
  one bypassed by none. Next: faults by time window and probability, and multi-fault
  (pairs of instructions).
- **Parts on their own supply (exists: patch 0011, `boards.power_domain`,
  `Node.part_power`).** A display or radio on its own regulator or load switch, switched
  by a test or by the firmware through a pin (the T-Deck's peripherals are, on GPIO10).
  Off, its parts leave their buses (an I2C part stops ACKing, an SPI part drives
  nothing); on again, each starts from its power-on state, and the firmware has to
  notice (a display that's asleep and dark, a radio that forgot its configuration).
  Next: a part's output pins (INT, BUSY, DIO1) going low while it's off.

## 4. Electromagnetic fault injection (EMFI)

A pulse from a probe over the chip does locally what a voltage glitch does globally:
instruction and data faults, register and memory bit flips. Modeled the same way as
glitches (3), with spatial choice: which unit is hit (a CPU core, its cache or SRAM, a
peripheral's registers) instead of the whole chip, and a fault model per unit (bit
flips, stuck bits, a skipped instruction). Same injector (`faults/`), same campaigns;
today a memory fault can already be aimed at one SRAM region or peripheral register.

## 5. Boards from KiCad

A board can be written by hand in `firmware/boards.py`, or read from the design:
- **From the schematic or the board file (exists: `kicad/kiboard.py`).** A netlist
  (`kicad-cli sch export netlist`) or a `.kicad_pcb` gives every part and every net;
  kiboard recognizes parts by their value, symbol and footprint (an ILI9341 module, an
  SX1262, an MCP23017, a button, a pull-up resistor), matches their pins by name (or
  datasheet pinout, or net name), and writes the QEMU board: each part on its bus, each
  line linked to the ESP32 pin its net reaches, I2C addresses from the address pins, the
  pull-ups and open drains the board has. Parts it doesn't know are listed, not guessed.
  `boot("kicad:board.kicad_pcb", ...)` runs firmware on it directly.
- **From the routed board.** The PCB file adds what the schematic doesn't have: trace
  lengths, which nets run side by side and for how long, distances to the radio's
  antenna and feed, ground pour. These set the EMI model's rates per net (2) and the
  radio's antenna placement (1).
- **Nets in openEMS (exists: `kicad/emsim.py`, optional).** A FDTD solve of chosen nets
  between two pads gives S-parameters, each net as a line (Z0, one-way delay) and the
  coupling between them; `--board-json` hands the delay and the line's capacitance to
  `la/pinsim.py` (`delay_s`, `c_trace`). Derived values for that geometry, not measurements.
- **A KiCad plugin (exists: `kicad/plugin/qemu_esp32_stress/`, `kicad/stressrun.py`).** An
  action plugin in the PCB editor that runs the emulation on the saved board with a chosen
  firmware image and stress profile (bus noise, pin glitches, or rates from
  `noiserate.py`), and shows the verdict, failures, serial output and each display's
  screen without leaving KiCad.
- **Wiring off the board (planned).** Fan and sensor cables as wires over the board in
  openEMS: a harness's lengths, routing and shielding, and the edges it carries (a 25 kHz
  PWM's energy is in its switching edges, tens to hundreds of MHz by rise time; the carrier
  itself is a circuit question, too slow for FDTD). Out: coupling into the board's nets
  and the antenna, as rates for the EMI model (2). First user: the MI50 fan hub's harness.
- **The antenna among solids (planned).** A board's antenna with what surrounds it: an
  enclosure or a GPU shroud from FreeCAD, read as STL through CSXCAD's `PolyhedronReader`,
  conductor or dielectric by material. Out: the shift in return loss and radiated power
  against free space, as the node's `antenna_dbi` in `radio/environment.py` (1). Without
  the module's own antenna geometry it uses the vendor's reference design, and says so.

The items above are scheduled in the cross-repository
[FreeCAD and openEMS plan](https://claude.ai/artifact/NFMy12pJkrYT9z2k2mQDWd): rates from
the routing and the KiCad plugin (EM-1), wiring off the board (EM-2), the antenna among
solids (EM-3). Their results are derived values for that geometry, not measurements.

## Status

| | Exists | Next |
|---|---|---|
| Radio | Shared air, hand-set links, positions, path loss, noise, interferers, SNR limits | Moving nodes, interferers as packets, Bluetooth on the same model, record and replay |
| Bus and pin errors | Bit flips (SPI, I2C), lost ACKs, pin glitches | Stuck lines, UART errors, SD CRC errors, noise tied to events |
| Supply | Brown-out detector, power cuts, parts on their own supply | Flash power-down in a dip, cuts mid-program/erase, outputs of unpowered parts |
| Glitches | Skips, register and memory faults at an instruction; campaigns | Faults by time and probability, multiple faults |
| KiCad | Boards from a `.kicad_pcb` or netlist; nets solved in openEMS (`kicad/emsim.py`) into pin delay and capacitance, and into coupled-noise margins and bus-noise rates (`kicad/noiserate.py`); a KiCad action plugin that runs firmware under a stress profile and shows its screens (`kicad/stressrun.py`) | Cable coupling and the antenna among FreeCAD solids in openEMS |
