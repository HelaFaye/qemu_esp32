# Hardware test firmware suite

This suite contains standalone ESP32-S3 applications for physical characterization.
It is separate from QEMU qtests and from third-party firmware that QEMU boots.
Every hardware run must preserve its serial log and matching logic-analyzer capture.

## Implemented targets

| Test ID | Firmware name | Directory | Purpose | Evidence |
|---|---|---|---|---|
| RMT-001 | `rmt-validate` | [firmware/rmt-validate](../firmware/rmt-validate/) | RMT TX/RX loopback; 59/60/61 us, 147/148/149 us and 200 us receive-duration cases | ESP-IDF 5.5.6 CI build passed; physical measurements pending |
| GPIO-001 | `gpio-validate` | [firmware/gpio-validate](../firmware/gpio-validate/) | GPIO2-to-GPIO4 loopback; 1 us, 10 us, 100 us and 1 ms pulses; interrupt edge counting | ESP-IDF 5.5.6 CI build passed; physical measurements pending |
| USB-001 | `usb-bridge-validate` | [firmware/usb-bridge-validate](../firmware/usb-bridge-validate/) | USB Serial/JTAG command/response transport, sequence preservation and malformed-command handling | ESP-IDF 5.5.6 CI build passed; physical host test pending |
| SDR-001 | `sdr-capture` | [firmware/sdr-capture](../firmware/sdr-capture/) | ESP32-S3 receive-only SDR tuning and I/Q snapshot capture using pinned upstream ESP-SDR | Upstream source pinned; build/flash and RF captures pending |

## Planned RFU / GBA targets

These identifiers are reserved for the next stages. They are not implemented firmware
yet; the dependencies below are real hardware/protocol gates, not arbitrary placeholders.

| Test ID | Planned firmware / harness name | Purpose | Dependency |
|---|---|---|---|
| RFU-001 | `rfu-baseband-selftest` | Synthetic I/Q generation, envelope extraction, Manchester timing recovery and bit recovery | Use the portable GBAGate decoder and host tests; keep the DSP independent of ESP-IDF |
| RFU-002 | `rfu-radio-replay` | Replay measured AGB-015-style bursts and characterize TX/RX turnaround | Validated TX-capable hardware path; upstream ESP-SDR S3 firmware is receive-only |
| GBA-001 | `gba-link-loopback` | GBA Link connector electrical survey and serial/RFU signal loopback | Verified connector pinout, voltage measurements, protected/level-shifted fixture and female connector |
| MGBA-001 | `mgba-usb-bridge` | Bridge real adapter traffic to mGBA over USB with replayable event logs | GBA-001 passes; versioned binary USB protocol and host-side mGBA integration |

## Order and acceptance

1. Run GPIO-001 and RMT-001 on the SuperMini with the 24 MHz analyzer. Verify the
   exact board revision and header labels before wiring.
2. Run USB-001 over native USB Serial/JTAG. This validates transport only; it does
   not validate RFU timing.
3. Run SDR-001 using the pinned upstream ESP-SDR revision. Capture a known signal
   and verify tuning, clipping, sample count and CRC before attempting RFU decoding.
4. Run RFU-001 against synthetic signals and saved SDR-001 captures. Do not invent
   the over-air preamble, packet framing, CRC or TDMA schedule; these require original
   AGB-015 captures.
5. Require a validated TX-capable path before RFU-002. Never connect RF outputs
   directly; use a properly attenuated conducted fixture or a second endpoint.
6. Require GBA-001 electrical and protocol loopback before testing a real AGB-015.
7. Only then run MGBA-001 with a real GBA Wireless Adapter and Pokémon Emerald.

The ESP32 must own real-time GBA serial/RFU timing. USB is a buffered host-control and
event transport, not a clock source. A logic analyzer validates digital pins; it cannot
directly measure a 2.4 GHz carrier or prove ASK modulation.
