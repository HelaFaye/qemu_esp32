# GPIO-001: ESP32-S3 GPIO electrical and interrupt characterization

Standalone ESP-IDF 5.5.6 application for the ESP32-S3 SuperMini. This test is separate
from RMT-001 and uses only GPIO output/input and the GPIO interrupt controller.

## Build and run

```sh
cd firmware/gpio-validate
idf.py set-target esp32s3
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

## Wiring

- Jumper GPIO2 (output) to GPIO4 (input).
- Logic analyzer D0..D5: GPIO1, GPIO2, GPIO4, GPIO5, GPIO7, GPIO10.
- Connect analyzer ground to board ground.
- Verify the exact SuperMini revision and header labels before wiring.
- Use 3.3 V-compatible analyzer inputs. Do not connect 5 V to ESP32 GPIO.
- GPIO5 is reserved as an ISR observation channel in the pin map; this first
  implementation counts GPIO interrupts in software and does not claim cycle-accurate
  ISR-edge timing.

## Cases

- GPIO-PULSE-001: 1 us high pulse
- GPIO-PULSE-002: 10 us high pulse
- GPIO-PULSE-003: 100 us high pulse
- GPIO-PULSE-004: 1 ms high pulse

Each pulse is bracketed by GPIO1 synchronization and GPIO7 test markers. GPIO2 is
looped back to GPIO4; the GPIO4 any-edge ISR must observe exactly two transitions.

This is a baseline characterization, not a claim that every GPIO matrix, pull, open-drain,
or interrupt-latency mode is covered. Those are separate cases to add after the baseline
capture and board pin map are verified.
