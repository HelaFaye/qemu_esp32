# Hardware test firmware suite

This directory contains standalone ESP-IDF applications for physical ESP32-S3
characterization. These are distinct from QEMU qtests and from third-party firmware
that QEMU boots. Every hardware run must preserve its serial log and matching logic
analyzer capture.

## Implemented applications

| Test ID | Directory / firmware name | Purpose | Current evidence |
|---|---|---|---|
| RMT-001 | [rmt-validate](../firmware/rmt-validate/) | RMT TX-to-RX loopback; 59/60/61 us, 147/148/149 us and 200 us RX boundary cases | ESP-IDF 5.5.6 CI build passed; physical measurements pending |
| GPIO-001 | [gpio-validate](../firmware/gpio-validate/) | GPIO2-to-GPIO4 loopback; 1 us, 10 us, 100 us and 1 ms pulses; interrupt edge count | CI build pending; physical measurements pending |
| USB-001 | [usb-bridge-validate](../firmware/usb-bridge-validate/) | USB Serial/JTAG console round trips, sequence preservation and malformed-command handling | CI build pending; physical host test pending |\n| SDR-001 | [sdr-capture](../firmware/sdr-capture/) | ESP32-S3 receive-only SDR tuning and I/Q snapshot capture using pinned upstream ESP-SDR firmware | Upstream firmware pinned; local build/flash and RF captures pending |

## Planned RFU / GBA applications

These names are reserved so firmware, captures, and reports use stable test identifiers.
They must not be represented as implemented until the hardware interface is fixed and
the application exists.

| Test ID | Planned directory / firmware name | Purpose | Dependency / gate |
|---|---|---|---|
| SDR-001 | `sdr-rfu-capture` | Validate the selected RF receive path, sample transport, tuning and capture integrity | Confirm the actual SDR-capable hardware path; the ESP32-S3's ordinary Wi-Fi/Bluetooth interface is not a raw ASK interface |
| RFU-001 | `rfu-radio-probe` | Radio reset/configuration, frequency, modulation and data-rate diagnostics | Select and document the actual RF transceiver/module and its electrical interface |
| RFU-002 | `rfu-baseband-loopback` | Replay/capture validation for envelope extraction, Manchester timing recovery and bit recovery | SDR-001 raw captures or deterministic synthetic I/Q; use host-tested portable decoder first |\n| RFU-003 | `rfu-radio-replay` | Transmit/replay of measured AGB-015-style bursts and half-duplex turnaround | Validated TX-capable hardware path; upstream ESP-SDR S3 firmware is receive-only |
| GBA-001 | `gba-link-loopback` | GBA Link connector electrical survey and serial/RFU signal loopback | Verified connector pinout, voltage measurements, protected/level-shifted fixture and female connector |
| MGBA-001 | `mgba-usb-bridge` | Bridge real adapter traffic to mGBA over USB with replayable event logs | GBA-001 passes; versioned binary USB protocol and host-side mGBA integration |

## Test order and acceptance

1. Run GPIO-001 and RMT-001 on the SuperMini with the 24 MHz analyzer. Verify the
   exact board revision and header pin labels before connecting anything.
2. Run USB-001 over the board's USB Serial/JTAG connection. This validates the host
   transport only; it does not validate RFU timing.
3. Freeze the radio hardware and schematic before implementing SDR-001 / RFU-001.
   Record the transceiver part number, board revision, reference clock, RF pin
   topology, logic voltage, reset/IRQ/bus pins and antenna/fixture details.
4. Use RFU-002 for host-side decoding of saved I/Q and synthetic waveforms. The\n   air packet format, preamble, CRC and TDMA schedule must come from real captures;\n   do not invent them.
5. Require a validated TX-capable path before RFU-003. Do not connect RF outputs\n   directly; use a properly attenuated conducted fixture or a second endpoint.\n6. Require GBA-001 electrical and protocol loopback before testing a real AGB-015.
7. Only then run MGBA-001 with a real GBA Wireless Adapter and Pokémon Emerald.

The ESP32 must own real-time GBA serial/RFU timing. USB is a buffered host-control and
event transport, not a clock source. A logic analyzer validates digital pins; it cannot
directly measure a 2.4 GHz carrier or prove ASK modulation.
