# Progress and engineering handoff

**Updated:** 2026-11-30 (America/Los_Angeles)
**Workstream:** ESP32-S3 fan-array controller emulation
**Branch:** [`wip/fan-v1-ledc-pcnt-waveforms`](https://github.com/HelaFaye/qemu_esp32/tree/wip/fan-v1-ledc-pcnt-waveforms)
**Pull request:** [#3 — ESP32-S3: emulate low-speed LEDC PWM outputs](https://github.com/HelaFaye/qemu_esp32/pull/3) (draft)
**Code checkpoint before this documentation update:** `60da208ff367bb545056e5653feb4ea8474e079a`

> This document is the handoff record, not a declaration that the current patch is validated. Patch 0031 has not yet completed a successful build-and-qtest CI run.

## Current state

| Area | State | Evidence / next gate |
|---|---|---|
| LEDC model | Implemented in patch 0031; **CI pending** | Four low-speed timers, eight channels, global APB/XTAL selection, Q8 divider, virtual-time PWM edges and qtest are in the patch series. Do not mark it complete until the current PR head builds and its qtests pass. |
| Patch-series application | Earlier failures corrected in the current patch; **latest head not yet checked** | The last completed run failed applying an older revision of patch 0031 at `hw/xtensa/esp32s3.c:605`. The SoC hunk was subsequently rebased to remove the complete patch-0018 LEDC shadow block, including its comment. |
| PCNT model | Not implemented | ESP-IDF 5.5.6 register/driver audit completed; exact register map and signal-routing dependency are recorded below. |
| Tach pulse source | Not implemented | Add only after PCNT and GPIO-matrix input routing are modelled and qtested. |
| Fan firmware integration | Boot smoke only; outputs disabled | The current firmware QEMU check does not validate PWM or tach behavior. Keep that limitation explicit. |

## LEDC implementation checkpoint

Patch [`0031-esp32s3-LEDC-low-speed-timers-and-PWM-waveforms.patch`](../patches/espressif-qemu/0031-esp32s3-LEDC-low-speed-timers-and-PWM-waveforms.patch) replaces patch 0018's register-only LEDC storage with an ESP32-S3 low-speed LEDC device.

Implemented in the patch:

- Four low-speed timers and eight low-speed channels.
- Global slow-clock selection through `LEDC_CONF` at offset `0x0D0`; APB is modelled at 80 MHz and XTAL at 40 MHz. RC_FAST is not modelled.
- Q8 timer divider and duty-resolution fields, timer count readback, pause and reset behavior.
- Channel register staging: `DUTY_START` marks a pending duty update; `LOW_SPEED_UPDATE` (`PARA_UP`) latches the staged channel configuration, HPOINT and pending duty.
- QEMU virtual-time scheduling of output transitions, routed to GPIO-matrix LEDC low-speed output signals 73–80.
- A qtest, `esp32s3-ledc-test`, for four independent 25 kHz / 10-bit outputs, duty behavior, GPIO-matrix routing/inversion, timer count and pause. The existing PHY qtest was changed to check legal LEDC divider/resolution readback instead of expecting the old shadow register block to preserve arbitrary values.
- Timer `TIMER_RST` is treated as a self-clearing pulse; the most recent model correction is in commit [`5acdb4b`](https://github.com/HelaFaye/qemu_esp32/commit/5acdb4ba1ee3983256d100de2e6f58bd5bc94c53).

Known scope limits: low-speed mode only; no high-speed mode, RC_FAST clock, hardware fade sequencing or fractional-duty dithering. The model schedules observable output transitions rather than every timer tick.

### CI and patch history

| Run / commit | Result | Notes |
|---|---|---|
| [Run 46563350172](https://github.com/HelaFaye/qemu_esp32/actions/runs/46563350172), old head `3ce9381` | Failed before QEMU compile/qtests | Python suite: 21 passed, 1 skipped. Patch 0031 did not apply at `hw/xtensa/esp32s3.c:605`; this is a superseded patch revision. |
| [Run 46564645556](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564645556), code checkpoint `60da208` | Queued at the time of this handoff | Current PR-triggered Espressif QEMU patch workflow. No pass/fail conclusion yet. |
| [Run 46564637636](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564637636), code checkpoint `60da208` | Queued at the time of this handoff | Push-triggered Espressif QEMU patch workflow. |
| [Run 46564637637](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564637637), code checkpoint `60da208` | Queued at the time of this handoff | Firmware-in-QEMU workflow; it is not evidence of PWM/tach correctness while outputs remain disabled. |

Relevant patch corrections already made:

- `3ce9381`: corrected the post-0028 SoC type spelling and restored patch trailer/context.
- `8b2a669`: removed the complete old LEDC shadow block from `esp32s3_ana_block` and `esp32s3_ana_word`.
- `5acdb4b`: modelled timer reset as a self-clearing pulse rather than a retained register bit.
- `60da208`: synchronized patch summary and unified-diff line counts after the reset change.

The run IDs above refer to the code checkpoint before this documentation update. These documentation commits advance the PR head and trigger new workflow runs; for acceptance, inspect the latest run whose `head_sha` exactly matches the final branch head after these docs commits.

## PCNT: verified design facts and implementation boundary

Source audit is against **ESP-IDF v5.5.6**, matching the fan-controller firmware branch.

- `DR_REG_PCNT_BASE` is `0x60017000`.
- The S3 exposes four PCNT units and two channels per unit (`SOC_PCNT_UNITS_PER_GROUP=4`, `SOC_PCNT_CHANNELS_PER_UNIT=2`). The fan firmware allocates one unit and one channel per tach input; it uses channel 0 in each allocated unit.
- Each unit has `CONF0`, `CONF1` and `CONF2` registers. `CONF0` contains the 10-bit glitch-filter threshold at bits 9:0, filter enable at bit 10, channel edge actions and level-control actions. `CONF1` holds threshold/watchpoint values; `CONF2` holds signed high/low count limits.
- Unit count registers are at offsets `0x30`, `0x34`, `0x38`, `0x3C`. The hardware count is interpreted by the ESP-IDF low-level driver as signed `int16_t`.
- Shared interrupt registers are `INT_RAW=0x40`, `INT_ST=0x44`, `INT_ENA=0x48`, `INT_CLR=0x4C`; per-unit status begins at `0x50`; shared control is `0x60`.
- In `PCNT_CTRL`, each unit has a reset pulse at bit `2*unit` and a pause control at bit `2*unit+1`; the peripheral clock-gate enable is bit 16.
- ESP-IDF converts `max_glitch_ns` to APB cycles using `esp_clk_apb_freq() / 1000000 * max_glitch_ns / 1000`. At 80 MHz, the firmware's 1,000 ns setting becomes **80 APB cycles**. The threshold field is 10 bits; the S3 HAL defines a maximum of 1023 cycles.
- GPIO-matrix PCNT pulse/control input selectors occupy signal indices 33–48: two pulse and two control inputs for each of the four unit input groups. Preserve input selection and inversion when wiring these to the PCNT model.

### Exact fan-firmware PCNT setup

`esp32-fan-array-driver/components/fan_tach/fan_tach.c` configures each of its four units with `low_limit=-1`, `high_limit=32767`, `accum_count=0`, a 1,000 ns glitch filter, and one pulse input GPIO. It sets positive edges to `HOLD`, negative edges to `INCREASE`, then enables, clears and starts the unit.

Do not merge the PCNT hardware filter with the GPIO timestamp filter. The firmware also installs a separate GPIO negative-edge ISR using `esp_timer_get_time()` and applies a 2,000 µs software minimum-edge interval. The PCNT counter is read-and-cleared for aggregate diagnostics; the per-edge timestamp stream is separately used by the RPM/phase controller. A narrow pulse can therefore be rejected by PCNT while its pad transition still reaches the independent GPIO ISR path.

### GPIO-matrix prerequisite

Patch 0001 currently stores writes to `FUNCn_IN_SEL_CFG` in `func_in_sel[]`, but its input-selector write path returns after storing the value; it does not propagate the selected GPIO level to peripheral input endpoints. Before PCNT firmware integration, add/test that pin-to-peripheral input path, including selected pin, input inversion and constant-zero/constant-one selection. Then connect the S3 PCNT pulse/control input lines to the matching GPIO-matrix signals.

## Next engineer: resume in this order

1. **Finish PR #3 validation first.** Check [PR #3](https://github.com/HelaFaye/qemu_esp32/pull/3) and the latest `Espressif QEMU patches` Actions run. Confirm its `head_sha` matches the latest branch head after the documentation commits. Do not rely on the queued run for the earlier `60da208` checkpoint if a later docs commit has already advanced the branch.
2. **If patch application fails, stop at the first hunk.** Reproduce with `patches/espressif-qemu/build.sh`; inspect the actual post-0030 file contents and rebase patch 0031 against that post-0030 state. Do not change `patches/espressif-qemu/BASE` to hide context errors. Keep the patch trailer, unified-diff hunk counts and summary synchronized.
3. **Once the patch stack applies, finish compilation and qtests.** Fix compiler/link errors first, then run `esp32s3-ledc-test`, the existing `esp32s3-phy-test`, and the full Espressif QEMU qtest workflow. Record the exact green commit and run IDs here.
4. **Implement the S3 PCNT device.** Start with the four units/two channels, register map above, signed counters, edge/level actions, per-unit limits, reset/pause, interrupt/watchpoint status and APB-cycle glitch filter. Add GPIO-matrix input routing as a separate, testable prerequisite rather than hardwiring tach GPIOs inside PCNT.
5. **Add PCNT qtests before the synthetic tach source.** Cover four independent units, both channels, positive/negative edge actions, control-level actions, signed count readback, limits/status, reset/clear/pause, interrupt clear/mask and sub-threshold versus accepted pulse widths. Exercise filter configuration at multiple APB clock assumptions rather than baking 80 cycles into the peripheral.
6. **Add a deterministic `fan-tach-source` device** only after PCNT and input routing pass. Give each port configurable RPM, pulses/revolution, pulse width, enable/stall, dropped edges and deterministic jitter. Drive the same GPIO/pin-link path used by real external signals.
7. **Enable firmware-level tests only after those layers pass.** Test duty-to-pin output, PCNT counts, the independent GPIO timestamp ISR, RPM changes, timeout/recovery and queue-drop behavior. Keep the existing outputs-disabled boot smoke as a separate baseline test.

## Sources

- [ESP-IDF v5.5.6 PCNT register definitions](https://github.com/espressif/esp-idf/blob/v5.5.6/components/soc/esp32s3/register/soc/pcnt_reg.h)
- [ESP-IDF v5.5.6 PCNT low-level driver](https://github.com/espressif/esp-idf/blob/v5.5.6/components/hal/esp32s3/include/hal/pcnt_ll.h)
- [ESP-IDF v5.5.6 PCNT driver](https://github.com/espressif/esp-idf/blob/v5.5.6/components/esp_driver_pcnt/src/pulse_cnt.c)
- [ESP-IDF v5.5.6 GPIO signal map](https://github.com/espressif/esp-idf/blob/v5.5.6/components/soc/esp32s3/include/soc/gpio_sig_map.h)
- [Fan tach implementation](https://github.com/HelaFaye/esp32-fan-array-driver/blob/wip/fan-rpm-controller/components/fan_tach/fan_tach.c)
- [Fan LEDC implementation](https://github.com/HelaFaye/esp32-fan-array-driver/blob/wip/fan-rpm-controller/components/fan_ledc/fan_ledc.c)
- [Patch-series README](../patches/espressif-qemu/README.md)
- [QEMU testing guide](testing.md)
