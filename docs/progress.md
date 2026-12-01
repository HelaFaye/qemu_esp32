# Progress and engineering handoff

**Updated:** 2026-11-30 (America/Los_Angeles)
**Workstream:** Cross-project ESP32 emulation accuracy; current implementation thread: ESP32-S3 fan-array controller
**Branch:** [`wip/fan-v1-ledc-pcnt-waveforms`](https://github.com/HelaFaye/qemu_esp32/tree/wip/fan-v1-ledc-pcnt-waveforms)
**Pull request:** [#3 — ESP32-S3: emulate low-speed LEDC PWM outputs](https://github.com/HelaFaye/qemu_esp32/pull/3) (draft)
**Code / CI checkpoint audited:** `3e8ed3bb1048a2e6bb7d3c85674447873570f9c2`
**Latest exact-head PR run:** [46566974734](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566974734) — failed during patch application, before QEMU build or qtests

> This document is the handoff record, not a declaration that the current patch is validated. Patch 0031 has not completed a successful full-series application, build, or qtest run. The latest exact-head CI run fails while applying patch 0031; compilation and qtests were skipped.

## Current state

| Area | State | Evidence / next gate |
|---|---|---|
| LEDC model | Implemented in patch 0031; **not validated** | Four low-speed timers, eight channels, global APB/XTAL selection, Q8 divider, virtual-time PWM edges and a qtest are present in the patch. No evidence yet that this code compiles or passes qtests. |
| Patch-series application | **Blocked** on current head | Exact-head PR and push workflows fail applying patch 0031 to `hw/xtensa/esp32s3.c` at the hunk reported around line 645. QEMU compilation and qtests do not run. See the CI table and reproduction instructions below. |
| PCNT model | Not implemented | ESP-IDF 5.5.6 register/driver audit completed; exact register map and signal-routing dependency are recorded below. |
| Tach pulse source | Not implemented | Add only after PCNT and GPIO-matrix input routing are modelled and qtested. |
| Fan firmware integration | Boot smoke only; outputs disabled | The current firmware QEMU check does not validate PWM or tach behavior. Keep that limitation explicit. |

## Cross-project objective and fidelity rules

This fan-controller branch is one workstream in the broader goal: make the emulator
accurate enough for the repository's different ESP32 projects to exercise real driver
paths, not build a fan-only mock. The plan's gbagate, SlimeVR and ESP-SDR workstreams
remain first-class users of shared silicon models.

For each model, state which level is demonstrated: register/driver compatibility,
functional behavior, timing, pin/bus waveforms, or analog/physical behavior. Keep these
claims separate. A boot test proves only that the tested boot path completed. It does not
prove register semantics, timing, signal routing, or behavior under errors and load.

Prefer documented register definitions and SDK/driver sources for semantics; qtests for
isolated state, interrupt and timing behavior; real firmware for integration; and
hardware captures when available. Pin each check to its chip variant, SDK version and
firmware revision. Keep approximations and unmodelled features explicit. Do not move
the MI50 fan's airflow, acoustic or thermal plant into QEMU; QEMU models the ESP32
controller's digital interface, while the cooling simulator owns the physical plant.

## Immediate blocker: patch 0031 does not apply

The current CI failure is not a compile error or a failing LEDC qtest. In both exact-head
Espressif QEMU workflows, patch application stops at `hw/xtensa/esp32s3.c:645` while
applying patch 0031. The `QTests` step is skipped. The firmware workflow stops at its
QEMU build prerequisite, so it provides no firmware integration result.

The failure was checked in run logs, not inferred from the PR summary:

- PR run [46566974734](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566974734)
  and push run [46566969454](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969454)
  both tested `3e8ed3bb1048a2e6bb7d3c85674447873570f9c2` and failed at patch application.
- Firmware run [46566969619](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969619)
  failed in the QEMU prerequisite; downstream firmware jobs were skipped.
- Legacy examples run [46566969496](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969496)
  passed, but is not evidence for the LEDC patch.

A partial manual reconstruction of selected `hw/xtensa/esp32s3.c` patch hunks found
the LEDC shadow-block context in the expected post-0018 state and could apply the
patch-0031 SoC hunks. That reconstruction did not replay every patch through Git and
did not reproduce the CI failure. Treat the failure's cause as **unresolved** until a
clean full-stack `git am` run captures the exact failing preimage.

### Next engineer: required completion sequence

1. Reproduce with `patches/espressif-qemu/build.sh` in a new empty workspace against
   the unchanged pinned `BASE`. Preserve the failed workspace and exact logs.
2. Inspect `git am --show-current-patch=diff`, the failing source region, working-tree
   diff, and the source blob hash. Compare all context with patch 0031's preimage.
   Regenerate/rebase patch 0031 from the exact post-0030 tree; do not guess at offsets.
3. Re-run the clean patch application. Only then compile QEMU and run the LEDC qtest,
   the existing PHY qtest and the complete Espressif QEMU qtest workflow.
4. Once LEDC is green, implement GPIO-matrix input propagation as an independently
   qtested layer, then the PCNT device and its qtests. Keep the PCNT hardware filter
   separate from the GPIO timestamp ISR path.
5. Add the deterministic tach source only after PCNT and GPIO input routing pass.
   Enable fan firmware outputs and integration tests only after those peripheral gates.
6. Update this handoff and `docs/plan.md` with the exact green source SHA, CI run IDs,
   test names/counts, remaining fidelity limitations, and next gate.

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
| [Run 46566974734](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566974734), PR event, head `3e8ed3b` | **Failed before build** | Exact current PR head. Python suite: 21 passed, 1 skipped. `patches/espressif-qemu/build.sh` failed applying patch 0031 at `hw/xtensa/esp32s3.c:645`; QTests skipped. |
| [Run 46566969454](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969454), push event, head `3e8ed3b` | **Failed before build** | Same patch-application failure on the exact same code SHA. |
| [Run 46566969619](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969619), firmware workflow, head `3e8ed3b` | **Failed at QEMU build prerequisite** | The `qemu` job fails during patch application; all firmware test jobs are skipped. No firmware result. |
| [Run 46566969496](https://github.com/HelaFaye/qemu_esp32/actions/runs/46566969496), legacy examples, head `3e8ed3b` | Passed | Unrelated ESP-IDF 4.1 legacy examples workflow; it does not validate patch 0031. |
| [Run 46563350172](https://github.com/HelaFaye/qemu_esp32/actions/runs/46563350172), old head `3ce9381` | Failed before QEMU compile/qtests | Python suite: 21 passed, 1 skipped. Patch 0031 did not apply at `hw/xtensa/esp32s3.c:605`; this is a superseded patch revision. |
| [Run 46564645556](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564645556), code checkpoint `60da208` | Queued at the time of this handoff | Current PR-triggered Espressif QEMU patch workflow. No pass/fail conclusion yet. |
| [Run 46564637636](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564637636), code checkpoint `60da208` | Queued at the time of this handoff | Push-triggered Espressif QEMU patch workflow. |
| [Run 46564637637](https://github.com/HelaFaye/qemu_esp32/actions/runs/46564637637), code checkpoint `60da208` | Queued at the time of this handoff | Firmware-in-QEMU workflow; it is not evidence of PWM/tach correctness while outputs remain disabled. |

Relevant patch corrections already made:

- `3ce9381`: corrected the post-0028 SoC type spelling and restored patch trailer/context.
- `8b2a669`: removed the complete old LEDC shadow block from `esp32s3_ana_block` and `esp32s3_ana_word`.
- `5acdb4b`: modelled timer reset as a self-clearing pulse rather than a retained register bit.
- `60da208`: synchronized patch summary and unified-diff line counts after the reset change.

The prior run IDs describe code head `3e8ed3b`. This documentation update advances the branch head and will trigger fresh runs; those runs must be checked independently, and a documentation-only pass must not be mistaken for LEDC validation.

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

1. **Reproduce the exact patch failure from a clean workspace.** Use the pinned `patches/espressif-qemu/BASE` and a new, empty build directory: `patches/espressif-qemu/build.sh /tmp/esp-qemu-ledc-repro`. Do not reuse a dirty checkout. Confirm that all patches 0001–0030 apply and that 0031 is the first failure.
2. **Inspect the actual post-0030 tree before editing patch 0031.** Capture `git status`, `git diff`, `git am --show-current-patch=diff`, the failing `hw/xtensa/esp32s3.c` region, and `git hash-object hw/xtensa/esp32s3.c`. Compare the actual preimage with patch 0031's `index` line and every old-context line. A partial replay of selected SoC hunks found the LEDC-shadow context present, but it did not reproduce the complete Git application and is not validation evidence. Do not change `BASE`, blindly shift hunk line numbers, or use fuzz/offsets to hide a real context mismatch. Regenerate patch 0031 from the exact post-0030 tree if that is the mismatch; keep the commit trailer, diffstat and hunk counts synchronized.
3. **Only after clean application, validate the implementation.** Compile QEMU, run `esp32s3-ledc-test` and `esp32s3-phy-test`, then run the full Espressif QEMU qtest workflow. Inspect every job and record exact green `head_sha` and run IDs. The firmware workflow's existing outputs-disabled boot smoke is not PWM/tach evidence.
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
