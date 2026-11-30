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
| USB-001 | [usb-bridge-validate](../firmware/usb-bridge-validate/) | USB Serial/JTAG console round trips, sequence preservation and malformed-command handling | CI build pending; physical host test pending |

## Planned RFU / GBA applications

These names are reserved so firmware, captures, and reports use stable test identifiers.
They must not be represented as implemented until the hardware interface is fixed and
the application exists.

| Test ID | Planned directory / firmware name | Purpose | Dependency / gate |
|---|---|---|---|
| SDR-001 | `sdr-rfu-capture` | Validate the selected RF receive path, sample transport, tuning and capture integrity | Confirm the actual SDR-capable hardware path; the ESP32-S3's ordinary Wi-Fi/Bluetooth interface is not a raw ASK interface |
| RFU-001 | `rfu-radio-probe` | Radio reset/configuration, frequency, modulation and data-rate diagnostics | Select and document the actual RF transceiver/module and its electrical interface |
| RFU-002 | `rfu-packet-loopback` | Bidirectional packet TX/RX, framing, timing, checksum and error recovery | RFU-001 passes; use a safe conducted RF fixture or second endpoint, never connect RF ports directly |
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
4. Require repeatable RFU-002 bidirectional packet results before attaching a GBA.
5. Require GBA-001 electrical and protocol loopback before testing a real AGB-015.
6. Only then run MGBA-001 with a real GBA Wireless Adapter and Pokémon Emerald.

The ESP32 must own real-time GBA serial/RFU timing. USB is a buffered host-control and
event transport, not a clock source. A logic analyzer validates digital pins; it cannot
directly measure a 2.4 GHz carrier or prove ASK modulation.
