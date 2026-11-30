# RMT validation firmware

Standalone ESP-IDF application for the RMT-001 ESP32-S3 SuperMini bench fixture.

## Build and flash

Use ESP-IDF 5.5.6 with the ESP32-S3 target:

```sh
cd firmware/rmt-validate
idf.py set-target esp32s3
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

The application prints JSON Lines to USB Serial/JTAG. Preserve the complete serial log with the matching logic-analyzer capture.

## Wiring

- Analyzer D0..D8: GPIO1, GPIO2, GPIO4, GPIO5, GPIO6, GPIO7, GPIO8, GPIO9, GPIO10 respectively; D9 is disconnected.
- Jumper GPIO2 (RMT TX0) to GPIO4 (RMT RX0).
- Connect analyzer ground to board ground.
- Do not connect analyzer channel inputs to the 5 V rail. Confirm the analyzer inputs are 3.3 V compatible.
- GPIO6/GPIO7 are used as marker GPIOs in this diagnostic build; do not attach I2C peripherals during this test.
- GPIO3 is deliberately unused because it is a strapping pin on this target family.
- D9 is reserved and left disconnected in the first firmware revision.

The current source exercises the primary TX/RX loopback boundary vectors. Secondary channel, ISR-latency, lifecycle-stress and GPIO-matrix tests are staged follow-up cases, not claimed as implemented by this initial firmware increment.

## First capture

In PulseView/sigrok:

1. Select the analyzer and set 24 MHz.
2. Enable D0-D8 and name them using the table above.
3. Trigger on D0 rising.
4. Capture the complete boot test sequence.
5. Save the native capture as `capture.sr` and export transitions as CSV.
6. Preserve the serial JSONL log beside the capture.

Expected case IDs are `RMT-RX-001` through `RMT-RX-007`, for low runs of 59, 60, 61, 147, 148, 149 and 200 microseconds.

The RX callback's returned symbol list is authoritative for what the peripheral received; the analyzer capture independently shows the physical wire waveform. A timeout is a test result and must remain in the log.
