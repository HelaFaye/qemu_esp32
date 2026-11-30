# SDR-001: ESP32-S3 ESP-SDR receive characterization

This target uses the upstream ESPARGOS/esp-sdr firmware, pinned in `COMMIT`.
It is intentionally not forked or copied into this repository. The upstream project
provides the receive-only firmware for the ESP32-S3 radio and its native USB Serial/JTAG
control protocol.

- Upstream: https://github.com/ESPARGOS/esp-sdr
- Pinned commit: `3ab3b65bb62f2d9427ee33c2c3b627427e729294`
- License: GPL-3.0-or-later (upstream)
- Target: ESP32-S3
- Supported snapshot rates: 80, 40 and 16 MS/s
- Capture format: packed signed 10-bit I/Q (`CAP20`)

## ESP-IDF pin

The pinned upstream `firmware-targets.json` selects ESP-IDF commit
`25fe69f946311abdaf9ad56591f25fedbc20ac98` for the ESP32-S3 profile.
Do not substitute ESP-IDF 5.5.6 without first verifying the upstream source against it.

## Build

Clone the upstream repository and check out the recorded commit:

```sh
git clone https://github.com/ESPARGOS/esp-sdr.git
cd esp-sdr
git checkout 3ab3b65bb62f2d9427ee33c2c3b627427e729294
```

Install and activate the ESP-IDF revision above using Espressif's normal
`install.sh` / `export.sh` process. Then build:

```sh
idf.py -B build-s3 -DIDF_TARGET=esp32s3 \
  -DSDKCONFIG=build-s3/sdkconfig \
  -DSDKCONFIG_DEFAULTS=sdkconfig.defaults.esp32s3 build
idf.py -B build-s3 -p /dev/ttyACM0 flash
```

The SuperMini must expose its native USB Serial/JTAG connection. Confirm the exact
board revision and flash size before flashing. Preserve the upstream license and
source attribution if redistributing its firmware image.

## First bench session

Use the GBAGate host capture tool (`tools/rfu_capture.py`) against the ESP-SDR
serial protocol. Begin with a quiet baseline, then a repeatable known signal. The
first RFU-oriented tuning target is 2432 MHz with 20 MHz bandwidth. Capture
`CAP20 16380 0` at 80 MS/s and preserve the raw samples, CRC, INFO/VERSION metadata,
gain and timestamps. Sweep gain rather than assuming a calibrated dB value.

A 24 MHz logic analyzer cannot observe the 2.432 GHz carrier. It can only monitor
digital control/marker signals. Use RF-safe fixtures and instrumentation appropriate
for the RF path; do not connect antenna or RF ports directly.

## Scope

SDR-001 establishes whether the S3 can tune and capture repeatable I/Q snapshots.
It does not establish continuous, gap-free reception, ASK transmit capability,
Manchester decoding, packet framing, TDMA, or interoperability with an AGB-015.
Those require separate RFU-002 / RFU-003 evidence.
