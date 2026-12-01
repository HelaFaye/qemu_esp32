# QEMU project progress

_Last updated: 2026-11-30 (America/Los_Angeles)_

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
