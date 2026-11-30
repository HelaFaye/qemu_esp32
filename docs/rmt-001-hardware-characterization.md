# RMT-001: ESP32-S3 SuperMini hardware characterization

Status: design baseline; hardware measurements are pending.

## Fixture

- Target: one ESP32-S3 SuperMini (ESP32-S3FH4R2 board profile).
- Analyzer: 10-channel USB logic analyzer, 24 MHz sample rate (41.667 ns/sample).
- Firmware: standalone ESP-IDF application, pinned to ESP-IDF 5.5.6 for the first reference run.
- Loopback: jumper RMT TX GPIO2 to RMT RX GPIO4. Do not connect two push-pull outputs together.
- UART logging remains on the board's USB Serial/JTAG interface; analyzer captures only the GPIO signals.

The analyzer's 24 MHz rate is appropriate for the microsecond-scale RMT cases here. It does not establish sub-sample edge timing, and it is not suitable evidence for nanosecond-scale glitches. Treat each measured edge as having at least one-sample quantization uncertainty.

## Analyzer channel assignment

This first-pass assignment uses the SuperMini's header GPIOs and avoids the board's documented I2C pair GPIO6/GPIO7 and the built-in WS2812 LED GPIO48. Verify the actual board revision and header labels before wiring. GPIO3 is not used.

| LA channel | GPIO | Role |
|---|---:|---|
| D0 | 1 | Test start / synchronization marker |
| D1 | 2 | RMT TX0 output; jumper to GPIO4 |
| D2 | 4 | RMT RX0 input; loopback observation |
| D3 | 5 | GPIO ISR entry/exit marker |
| D4 | 8 | Deferred-task marker |
| D5 | 9 | Test-case marker |
| D6 | 10 | RMT TX1 output; optional second loopback |
| D7 | 11 | RMT RX1 input; optional second loopback |
| D8 | 12 | Error / timeout marker |
| D9 | 13 | Reserved marker / spare |

GPIO numbers above are firmware GPIO numbers, not analyzer channel numbers. The RMT-001 firmware must print the selected map at boot. If a particular SuperMini revision does not expose one of these pins, change the single board pin-map header and preserve the analyzer channel roles.

## Test firmware responsibilities

The application is intentionally independent of GBAGate. It must:

1. Print a machine-readable run header: schema version, board identifier/revision (operator-supplied if unknown), chip revision, ESP-IDF version, CPU/APB clock information, RMT resolution, pin map, and test-vector revision.
2. Run deterministic test IDs in a fixed order, with a sync marker around each test.
3. Generate RMT waveforms from explicit level/duration vectors, not delay-loop approximations.
4. Arm RX before TX, use GPIO2-to-GPIO4 loopback, and record the receive symbols, callback status, timeout, and elapsed time.
5. Emit ISR and task marker transitions for the interrupt-latency case.
6. Report failures without aborting the rest of the suite; finish with a summary and stable exit/status code.
7. Never drive the same GPIO from both an RMT channel and a GPIO marker at once.

## RMT test vector set

Use a 1 MHz RMT resolution initially (1 tick = 1 us), then add a separate higher-resolution case only if the board/driver supports it reliably.

| ID | Vector | Purpose |
|---|---|---|
| RMT-TX-001 | 1 us high / 1 us low repeated | Minimum practical pulse pair and alternating levels |
| RMT-TX-002 | 10 us high / 10 us low | Basic pulse accuracy |
| RMT-RX-003 | 10 us high followed by low runs of 59, 60, 61 us | Boundary around the known 60 us RX-run concern |
| RMT-RX-004 | 10 us high followed by low runs of 147, 148, 149 us | Long-run boundary characterization |
| RMT-RX-005 | 10 us high / 200 us low / 10 us high / 20 us low | Long idle/run and resynchronization |
| RMT-TX-006 | Alternating unequal durations and levels | Symbol ordering and level preservation |
| RMT-TX-007 | Buffer-length sweep across RMT memory block boundaries | Threshold/refill and buffer-boundary behavior |
| RMT-LIFE-008 | 1,000 enable/receive/disable cycles | Channel lifecycle and resource leaks |
| RMT-LIFE-009 | Stop/delete/recreate while RX is armed | Cancellation and recovery behavior |
| RMT-SYNC-010 | Two TX channels started sequentially from one task | Start skew and independent channel behavior |

Durations are requested values, not expected measured values. The hardware reference records the actual captured edges and the RX driver's returned symbols. Do not silently round or normalize away differences.

For the RX boundary cases, the low interval must be bounded by following transitions so it is not confused with the receiver's terminal idle threshold. The RX idle threshold must be configured above the longest interval under test. Record the exact threshold in the run metadata.

## Capture and comparison

Store one run per directory:

`reference/esp32s3-supermini/<run-id>/`

Required artifacts:

- `run.json`: firmware metadata, pin map, test IDs, configuration and summary.
- `serial.jsonl`: one JSON object per event/result, including raw RX symbols.
- `capture.sr`: native sigrok/PulseView capture.
- `capture.csv`: exported digital transitions with channel names.
- `capture.sha256`: SHA-256 hashes for raw and derived artifacts.
- `notes.md`: board revision, jumper wiring, analyzer model/firmware, threshold/trigger settings and anomalies.

The comparison tool should decode transition timestamps, align captures on D0, compare edge count/level/order, and report per-edge delta plus min/median/p95/p99/max. At 24 MHz, a one-sample capture quantization tolerance is 41.667 ns; report raw deltas and use a separately declared tolerance rather than editing measured values.

## QEMU validation boundary

The current QEMU branch has an RMT TX register/memory/interrupt model (patch 0022), but its documented limitations include no RMT RX model and no physical pin waveform output. Therefore:

- Hardware TX/RX captures establish the reference behavior.
- Existing QEMU qtests continue to validate TX register behavior, threshold interrupts and TX-end handling.
- Firmware-on-QEMU is not yet an end-to-end RMT loopback pass. A receive timeout under QEMU is expected until RX is modeled and wired through the GPIO matrix.
- The next emulator implementation step is to drive RMT TX levels onto the GPIO matrix at virtual timestamps, then implement RX edge/duration capture, idle threshold, memory writes, and RX interrupts. Add qtests from the measured reference vectors before calling the feature hardware-validated.

Do not compare QEMU host wall-clock time to the analyzer. Compare virtual-time edge sequences after applying the documented virtual-clock-to-hardware calibration.

## Acceptance gates

1. Firmware builds reproducibly with the pinned ESP-IDF version and records its version.
2. TX vectors decode to the expected level/duration sequence on the analyzer.
3. RX symbols match the analyzer-decoded loopback sequence within the declared RMT tick quantization.
4. The 59/60/61 us and 147/148/149 us cases are separately recorded; no conclusion is inferred from only one threshold point.
5. Lifecycle stress completes without channel leaks, unhandled errors, or progressive heap loss beyond a documented stable baseline.
6. QEMU tests are explicitly labeled TX-only until TX pin output and RX are implemented.
