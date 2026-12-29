# Patches to Espressif's QEMU

Peripheral models for the ESP32-S3, so firmware for real boards (displays, touch, SD
cards, buttons, links) runs under QEMU with its own drivers, and tests can check what it
does on its pins and buses. They apply to Espressif's QEMU (`esp-develop`) at the commit
in `BASE`; `build.sh [dir]` fetches it, applies them and builds `qemu-system-xtensa`.

| Patch | What |
|---|---|
| 0001 | GPIO pins as wires: levels from GPIO_OUT or peripheral signals (GPIO matrix), external drives, IO_MUX pulls; IN reads them; edge and level interrupts to the CPU |
| 0002 | GP-SPI2/3 masters (W buffer and GDMA, all phases, chip selects, timing at the configured clock); `esp32s3.pin-link` to wire boards from the command line |
| 0003 | SPI displays `ili9341` `ili9488` `st7735` `st7789` `st7796` `gc9a01` (MIPI DCS; each a screen `screendump` can capture), `xpt2046` touch, `ssi-sd` SD cards with `drive=` |
| 0004 | I2C0/I2C1 masters (`i2c0`, `i2c1` buses): command lists, FIFOs, ACK checks, interrupts, SCL timing |
| 0005 | I2C board devices: `ssd1306`/`sh1106` OLEDs (screens), `gt911` `cst816` `ft6336` touch, `tdeck-keyboard`, `mcp23017`; `gpio-button` (buttons and rotary encoders on pins or expander lines) |
| 0006 | `sx1262` `sx1261` `sx1268` LoRa radios: the SX126x command set, BUSY/DIO1/NRESET, time on air; packets between QEMUs over a chardev (`radio/airhub.py` for meshes) |
| 0007 | USB Serial/JTAG (S3, C3): the serial side, the host as the -serial after the UARTs (S3: 4th), SOF frames while plugged in |
| 0008 | SD cards in SPI mode: CMD9/CMD10 (CSD, CID) answer from the transfer state ACMD41 leaves the card in, and CMD13 answers SPI's R2 (R1 and a status byte), not the SD bus's 16-byte one, so hosts that read the CID to mount a card (ESP-IDF's sdspi) can |
| 0009 | GT911 INT held until the host takes the report (or while touched, in its level modes), as drivers that poll INT expect; the S3 PHY's peak-detector calibration completes, so Wi-Fi/Bluetooth start-up gets past it |
| 0010 | The S3's supply and brown-out detector: `vdd-mv` on `/machine/soc/rtc_cntl`, set at run time (`qom-set`); RTC_CNTL's interrupts (on RTC_CORE) and BROWN_OUT register: below `bod-mv` (2440) the detector trips (DET, its interrupt, a brown-out reset with RST_ENA); below `por-mv` (1800) the chip is off, and the supply's return is a power-on reset |
| 0011 | `power-domain`: board parts on a switched supply (`devices=lcd:touch`), by `qom-set ... on` or by a pin (`switched=on` and a `pin-link` to its `enable` line: a regulator's enable, T-Deck's BOARD_POWERON). Off, its SPI and I2C parts leave their buses (no ACK, nothing on MISO); on again, each is cold-reset |
| 0012 | `bus-noise`: errors on parts' wires (`devices=touch:exp`): bit flips on SPI (MOSI and MISO, while selected) and I2C (both ways) at `ber` per bit, `burst` bits at a time, and lost I2C ACKs at `nack`; rates set at run time, `flips`/`nacks` count what was injected, `seed` repeats it. `pin-glitch`: pulses pulling a pin low (open-drain through a `pin-link`), at random (`rate` a second) or on demand (`pulse`) |
| 0013 | SD cards in SPI mode: an illegal command's error isn't carried into the next command's R1 (ESP-IDF 5.5.1's sdspi probes CMD5/CMD52, then read CMD59 as rejected and failed the mount) |
| 0014 | `gpio-button` encoders: edges 2 ms apart (`edge-us`), slow enough for firmware that polls its encoder pins each tick |
| 0015 | Wi-Fi start-up completes: the PHY's TX DC-offset, IQ-estimation and temperature-sensor waits and the MAC's reset read as done, and the analog, SENS, baseband and MAC blocks keep what's written; a station starts and scans (no frames: no networks). SAR ADC conversions finish, reading mid-scale |
| 0016 | `screendump` writes a screen's rows exactly (a width whose bytes weren't a multiple of 4, as 170, came out sheared) |
| 0017 | LCD_CAM's LCD side (S3): 8080/i80 parallel displays on its bus `lcd` (the same panels as on SPI): command, dummy and data phases, data from the GDMA (as long as the descriptors, ALWAYS_OUT, or CYCLELEN), byte and bit order, D/C levels, CS and D/C through the GPIO matrix (132, 153), the done interrupt. Not its RGB mode, nor the camera side |
| 0018 | LEDC keeps what's written (its frequency reads divided by a divider of 0) |
| 0019 | Wi-Fi frames (S3), with `-nic user,model=esp32_wifi`: the MAC's transmit and receive DMA, and an access point emulated in QEMU (beacons, probes, open authentication, association) bridged to QEMU's network: DHCP, the host at 10.0.2.2, `hostfwd=` back in. Its open network is "Open Wifi" on channel 4 (`-global esp32_wifi.ssid=` renames it), with five more to scan. With no eFuse file, the chip's MAC is the NIC's. From Martin Johnson's ESP32 emulation ([a159x36/qemu](https://github.com/a159x36/qemu)) and Clemens Kolbitsch's QEMU WLAN emulation (MIT), with the receive registers ESP-IDF 5.4 follows. Open networks only: no WPA2 |
| 0020 | Wi-Fi (S3): every length the guest or the network controls is bounded -- TX and RX DMA against the frame and the guest's buffer, a beacon's SSID (32 octets), the Ethernet frame rebuilt for and taken from QEMU's network -- and what does not fit is dropped and logged as a guest error. Negative QTests for each |
| 0021 | The MMU's flash pages (S3): unmapping one virtual page leaves the flash page alone while another entry still maps it, and an entry that was already invalid clears nothing. ESP-IDF's esp_image_verify() (Arduino's `ESP.getSketchSize()`/`getSketchMD5()`, OTA) maps the running app a second time and unmaps it; clearing the shared page filled the running code with 0xdeadbeef |
| 0022 | `esp32s3.rmt`: the RMT's transmit channels (S3). Registers and channel memory (RMTMEM) keep what's written; TX_START sends a channel's symbols in virtual time, with TX_THR_EVENT every TX_LIM symbols (a driver's ping-pong refill) and TX_END at the end marker; continuous mode repeats. ESP-IDF's rmt_tx and Arduino's RGB_BUILTIN/`neopixelWrite()` finish instead of waiting forever. The pin isn't driven: `/machine/soc/rmt`'s `last-frame` holds the last transmission's bits as hex (a long high is a 1, as WS2812s read it) and `frames` counts them. Not the receive side, carrier, loop counting or DMA |
| 0023 | Wi-Fi (S3): a reply to a broadcast reaches the station from the host's alias 10.0.2.2, not from 127.0.0.1 as libslirp passes it, so discovery by broadcast (SlimeVR's handshake) learns an address it can reach |
| 0024 | `icm45686`: TDK's 6-axis IMU on I2C (0x68/0x69), as SlimeVR's driver uses it: its FIFO at 204.8 Hz in the 20-bit format (accel at 102.4 Hz), +-32 g and +-4000 dps; the motion set at run time (`gyro-x`/`-y`/`-z` in mdps; the attitude integrates and gravity follows it; `temperature-mc`); the indirect registers, and its aux I2C master reporting done with no magnetometer |
| 0025 | USB Serial/JTAG: SERIAL_IN_EMPTY is the IN FIFO's state, raised while it's empty, not only once on a flush (Arduino's USB CDC waited on it for its next write) |
| 0026 | Wi-Fi (0020): a qtest of a data frame too short for its LLC/SNAP header and FCS, whose Ethernet payload (frame_length - 36) wrapped: against 0019 alone it kills QEMU |
| 0027 | `icm45686` (0024): the sensitivities are the 20-bit values' (it sent 16 times the motion), and its FIFO fills from power-up, not from the first read (SlimeVR's first read found nothing and gave the IMU up). Read-only `attitude-w`/`-x`/`-y`/`-z` (millionths) and `fifo-frames`, to check a fusion against |
| 0028 | `esp32s3.sdr` (`/machine/soc/sdr`): the radio as a software-defined radio, the MAC's debug dump engine's receive side, as ESPARGOS esp-sdr and esp-sdr-zephyr use it: a capture (DUMP_CTRL 0x60033d5c: count, 80/40/16 MS/s, trigger, done in virtual time) writes I/Q words (I, negated Q, the gain index) into the SRAM bank SRAM_USAGE_3 (0x600c101c) hands it. The samples come from a scene (`scene`: tones, noise, AM bursts with Manchester data as gbagate's GBA Wireless Adapter work makes them) heard relative to the LO. The analog I2C master's commands address the analog blocks' registers (reads return what was written), and the LO follows the RF PLL's fractional-N divider, the LO's 5/6 divider and the PHY's channel hop (`tuned-khz`). The AGC block keeps what's written (the calibrated gain range). Not yet: circular captures, transmit, gain, manual gain's readback. `-global driver=esp32s3.sdr,property=scene,value=tone,,f=2437.25,,a=200` |
| 0029 | `esp32s3.gpio` logic analyzer: `la-file` (a VCD: each pad change in virtual ns, PulseView imports it) and `la-pins` (a mask); set over QMP it starts and stops a capture. Host tools in `la/` |
| 0030 | `icm45686-spi` and `i2spi-chain`, for SlimeVR trackers on I2SPI chains (SPI data, I2C selection). `icm45686-spi`: 0024's ICM-45686 on SPI, the same chip (a core both types share), selected by its `ssi-gpio-cs` line; `fights` counts bytes it moved while another one was selected. Both types gain `frames-read`. `i2spi-chain`: protocol v3 nodes behind one I2C address (`nodes=1:2/3`, absent ones left out), each channel gating an SPI part's chip select (`links=0x10=imu1:...`) with the strobe (an `esp32s3.pin-link` to its `strobe` line) or by SET_CS in software mode; identity reads; sensor power that starts off and resets the part when it comes on; fan-hub selectors (`fan-hubs=1/2`) with locally powered S3 targets and live per-node READY inputs (`ready` GPIO line, index=node id) exposed as identity bits 4/5; `version` and `misflash`; `fights`, `armed`, `frames`, `arms`, `powered` read back. Not chained I2C sensors (gated SCL) or magnetometers |
| 0032 | CCOUNT at the CPU clock (S3): the cores' clk-in follows SYSTEM_SYSCLK_CONF and SYSTEM_CPU_PER_CONF (PLL 80/160/240 MHz, XTAL or RC_FAST over PRE_DIV_CNT + 1) instead of staying at 40 MHz, so `esp_rom_delay_us()` and other CCOUNT-timed waits no longer run 6 times slow at 240 MHz. Found by `firmware/gpio-validate`'s logic analyzer capture |
| 0033 | `i2spi-chain` (0030): a full chain, every one of its 240 targets (15 nodes of 16 channels) linked to a part; it took 64. `esp32s3-i2spi-test` builds one: 240 `icm45686-spi`, the same part on every channel, each reached alone by its target, none ever selected with another |
| 0034 | SYSTEM_PLL_FREQ_SEL (0032): 1 is the 480 MHz PLL and 0 the 320, as ESP-IDF and the TRM have it; the model had them inverted, harmless while the register ignored writes. Since 0032 keeps them, an Arduino-ESP32 3.3 app read back 240 MHz from a 320 MHz PLL and aborted in `setCpuFrequencyMhz()` before `setup()`: every SlimeVR S3 boot. The reset value is the chip's (480 MHz) again; `esp32s3-clock-test` uses the chip's encoding |
| 0035 | `esp32s3.uart`: TXD on its pin. Each byte the TX FIFO takes is also sent on the GPIO matrix's U0/U1/U2TXD signal (12, 15, 18; idle high) in virtual time: start bit, 5-8 data bits, parity, 1/1.5/2 stop bits, TXD_INV and TXD_BRK, at the bit time the dividers give (CLK_CONF source and pre-divider, CLKDIV and its fraction); each byte keeps the format and rate it was written with. TX_DONE and FSM_STATUS.ST_UTX_OUT stay busy until the last stop bit, so `uart_wait_tx_done()` waits for the wire. The chardev still gets each byte at once. Not the gap between bytes (TX_IDLE_NUM), RTS/DTR, IrDA or RXD from a pin |
| 0036 | `esp32s3.rmt` (0022): the TX channels' symbols on their pins (RMT_SIG_OUTn, GPIO matrix 81 + n), both levels at their times, batches back to back on the channel's own clock; the idle level after the end marker (IDLE_OUT_EN/LV); TX_STOP cuts it. The tick is the group clock (RMT_SYS_CONF: source, 1 + SCLK_DIV_NUM + DIV_A/DIV_B) over DIV_CNT; it ignored the group divider, so ESP-IDF's 10 MHz came out 8 times fast. Not the carrier (only its envelope; logged) |
| 0037 | `esp32s3.ledc`: the LED PWM controller, which only kept its registers, as a model with PWM on the pins (LEDC_LS_SIG_OUTn, GPIO matrix 73 + n): 8 channels on 4 timers, the tick from LEDC_CONF's clock over CLK_DIV (10.8), 2^DUTY_RES ticks a period, high from HPOINT for DUTY (its 4 fraction bits dithered over 16 periods), IDLE_LV; updates from the next period on LOW_SPEED_UPDATE; fades (DUTY_START, SCALE, CYCLE, NUM, DUTY_CHNG_END), overflow and overflow-count interrupts, DUTY_R, the timers' VALUE. Periods under 100 ns aren't drawn |
| 0038 | `esp32s3.gpspi` (0002): CS stays active until TRANS_DONE (it went inactive at once: a zero-width CS on a logic analyzer); SCLK and MOSI (FSPICLK/FSPID, SPI3_CLK/SPI3_D) bit by bit at the SPI clock in the mode CK_IDLE_EDGE and CK_OUT_EDGE select, after the CS setup cycles, while the logic analyzer records a pin they reach (`esp32s3_gpio_signal_recorded()`); SCLK idles at CK_IDLE_EDGE. Not MISO or the quad lines |
| 0039 | `esp32s3.i2c`: the transaction's timeline from the chip's timing registers (SCL low/high/wait, SDA hold, START/repeated START/STOP setup and hold, in I2C clock cycles), its interrupts at the end; SCL and SDA (I2CEXTn's 89/90, 91/92, open drain) and the device's ACKs and data on SDA drawn on it while the logic analyzer records them. The GPIO's new `sig-low` lets a bus device hold a signal's pins low (wired AND) |
| 0040 | `esp32s3.sdr` (0028): a channel between each tone or AM source and the receiver, after circuitRF's models: `fade=rayleigh|rician` (`k` dB, Doppler `fd` Hz; 16 sinusoids, following virtual time, seeded) and up to four `echo=ns:dB[:deg]` copies, each delayed and turned by its delay at the RF frequency. For gbagate's Wireless Adapter decoder against a believable 2.4 GHz signal, not a perfect one |
| 0041 | `esp32s3.gpio` (0029): `la-drive=on` records each pin's drive (`GPIOn.oe`: the chip's push-pull or open-drain low, a bus device's low, an outside drive) and the chip's pull (`GPIOn.pull`: 1, 0, z) beside its level, for `la/pinsim.py`'s analog edges. Off by default; the level wires are unchanged. `la-pins` and `la-drive` are taken when a recording opens (set mid-way, they apply to the next), so a file never holds a wire its header didn't declare |
| 0042 | `esp32.uart`: clearing RXFIFO_TOUT with bytes still in the FIFO arms the timeout again. Bytes that came while ESP-IDF's handler drained the FIFO, and whose own timeout fired before its INT_CLR, stayed in the FIFO below the full threshold until more came: gbagate's tunnel lost a message to it under load. `esp32s3-uart-rx-timeout-test` fails without it |
| 0043 | `esp32s3.sdr` (0040): a test only. The fading's distribution over 300 seeds against the closed form (Rayleigh P(< -10 dB) 0.0952, Rician K = 10 dB P(< -3 dB) 0.0999), the same points radio/'s per-packet fading is tested at |
| 0044 | `esp32s3.gpspi` (0002): GP-SPI2/3 slave transfers following ESP-IDF `spi_slave` (v5.5/v6.1): `CMD.USR` arms; a CS-framed master transfer moves both directions through GDMA or W0–W15; `SLAVE1.DATA_BITLEN`, `TRANS_DONE` and done bits update on CS deassertion; `SOFT_RESET` disarms. Adds `esp32s3.exi-host`, a test-side GP-SPI master driven over a chardev (`xfer`, `wait`, `int`, `waitint`, `time`) with virtual-time answers. It does not emulate GameCube EXI channel arbitration or DMA. Assumptions: an unarmed slave ignores a transfer and sends 0xFF; bytes beyond TX data are 0xFF. |
| 0045 | `esp32s3.timg` (base model): the MWDT applies `WDTCONFIG0`–`WDTCONFIG5` when written. ESP32-S3 has no `WDT_CONF_UPDATE_EN`, and ESP-IDF's S3 HAL never writes it, but the shared model waited for it, so every stage stayed OFF and neither the Task Watchdog nor the interrupt watchdog fired. A class flag (`m_wdt_no_conf_update`) set for S3 only; write-protection still applies; targets with the bit are unchanged. |
| 0046 | `esp32s3.gpspi` (0044): slave `SLAVE1.DATA_BITLEN` is the armed length less one once a transfer reaches the TX DMA chain's length (also when the master clocks more), and the bits received for a shorter transfer, as ESP-IDF's `spi_slave_hal_store_result()` expects; 0044 wrote bits − 1 always, so the driver reported a 16-bit partial transfer as 15. Without a TX DMA chain (W0–W15) a transfer still counts as complete. Follows the driver contract; not checked against an ESP32-S3. |
| 0047 | `esp32s3.exi-host` and `esp32s3.gpspi` (0044, 0046): persistent chip select. A GameCube host runs several EXI operations under one chip select and decides what to clock next from what came back, so one SPI transaction can arrive in pieces. New exi-host commands `sel`, `clk HZ HEX` (CS kept low) and `desel` (answers the bits clocked, after TRANS_DONE). The slave transfer is split into select, clock and deselect: select takes the armed TX data once (the GDMA model reads from a chain's head on every call), deselect delivers the received bytes and raises TRANS_DONE with `DATA_BITLEN` from the bits clocked. `xfer` is select + clock + deselect and behaves as before; it is refused between `sel` and `desel`. |
| 0048 | `esp32s3-exi-host-test` follow-up: linked GDMA TX/RX descriptors across buffer boundaries, partial final RX data and descriptor writeback, plus `SOFT_RESET` cancellation of a pending completion and successful re-arm. PR #7 is based on `master` at `79ab3c1a`; exact-base CI [50532758027](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532758027) passed patch application, build and all five EXI-host qtests. Virtual qtest coverage only, not proof of physical CS-abort behavior. | Regenerated as 0048 on top of 0045–0047 (2026-12-23): only the test-registration hunk needed redoing.
| 0049 | ESP32-S3 GPIO matrix peripheral inputs: 256 named `sig-in` routes for pad/constant selection, inversion, `SIG_IN_SEL` and `FUN_IE`. Patch/build/qtests passed in [50529153897](https://github.com/HelaFaye/qemu_esp32/actions/runs/50529153897), including `/xtensa/esp32s3/gpio/peripheral_input_matrix` and all EXI-host tests. Current PR head `8af3a008` has patch [50530053134](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530053134), build/test [50530045660](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045660), firmware [50530045680](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530045680), and legacy [50530046066](https://github.com/HelaFaye/qemu_esp32/actions/runs/50530046066) checks active. Direct IO_MUX bypass/APB synchronization and pin-edge slave waveforms remain unmodeled. | Regenerated as 0049 on top of 0045–0048 (2026-12-23); it applied with one hunk offset by a line.
| 0050 | `esp32s3.exi-host` (0044, 0047): a command line fits the advertised `XFER_MAX` of 8192 bytes. The 16384-byte line buffer was too small for 8192 bytes of hex plus `xfer HZ `/`clk HZ `, and `receive()` silently dropped the excess and ran the command anyway: an odd cut gave `err hex bytes`, an even one clocked fewer bytes with `ok` (`clk 27000000 ` + 8192 bytes clocked 8185). The buffer is now sized from `XFER_MAX`, and a line that still overflows is refused whole (`err line too long`). Qtest `max-transfer`: 8192 bytes by `xfer` and by `clk` all come back, 8193 are refused, a 20000-byte line is refused whole and the next command works; it fails without the fix. |
| 0051 | `esp32s3-exi-host-test` (0048, 0050): the tests wait on events, not on host time. Under `--enable-asan --enable-ubsan`, `soft-reset-pending-transfer` lost a race: a 50 µs host sleep let the reset come before QEMU took the `xfer` line. It now waits until the received byte is in W0, with virtual time frozen. And `read_reply`'s 20,000-try limit, about 1 s of host time, ran out on `max-transfer`'s 16 KiB line, which the EXI host takes a byte at a time; the limit is now 30 s of host time, for hangs only. No assertion changes, and no sanitizer report in any suite. |
| 0052 | `icm45686` (0024, 0027, 0030): the output rates follow `GYRO_CONFIG0` and `ACCEL_CONFIG0` (ODR codes 3-12 on the 32.768 kHz clock: 0x8 204.8 Hz, 0x9 102.4, 0xA 51.2). Frames come at the faster rate; the slower sensor's header bit is clear, reading -32768, between its samples. Other codes (0 after reset) keep 204.8/102.4, so SlimeVR's default codes give the same frames as before. `esp32s3-i2c-devices-test` `imu_odr` |
| 0053 | `esp32s3.gpspi` slave and `esp32s3.exi-host` (0044, 0047): TRANS_DONE comes before the host's answer, timed from one reading of the virtual clock. Under `-icount` the vCPU runs while the main loop handles chardev input, so the EXI host and the slave can't count on one virtual timer having run before another. `desel` timed its answer from `now + 2` and the slave its TRANS_DONE from a later reading, `now' + 1`, which could be after the answer; and a TRANS_DONE that was due could still be pending when the next command arrived (traced: 2.4 µs). Either way the next `sel` found CMD.USR still set and was served the ended transaction again (exi-slave's intermittent `seq N after N`). `slave_select` now first completes a TRANS_DONE still due, and `slave_deselect` takes TRANS_DONE's absolute time and `slave_transfer` the master's `now`. Qtest `session-late-trans-done` holds TRANS_DONE back with the new test property `trans-done-delay-ns` (default 0) and checks the next `sel` finds the slave unarmed and the ended transaction completed; it fails without the fix. All 24 suites pass (110 tests) |

## 2026-12-19 — PR #7 retargeted to merged master base

QEMU PR [#6](https://github.com/HelaFaye/qemu_esp32/pull/6) merged to master at
79ab3c1a3189337cf761bd5d4b4d9ea1d86e10ff. PR [#7](https://github.com/HelaFaye/qemu_esp32/pull/7)
is now retargeted from feat/esp32s3-gpspi-slave-exi-host to master; the base SHA is the exact
merge commit above. Its source head remains 961b87a2aef4af36e889a736dbf95d5b27f541de.
The effective diff contains patch 0045 and its supporting plan/progress/testing/catalogue docs.

Exact-`master`-base validation is now green:
- PR workflow [50532758027](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532758027)
  passed host tools, patch application, QEMU build and all configured QTests; all five EXI-host
  cases passed.
- Push QEMU patch workflow [50532752937](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752937),
  firmware matrix [50532752981](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752981),
  and legacy ESP-IDF 4.1 [50532752932](https://github.com/HelaFaye/qemu_esp32/actions/runs/50532752932)
  also passed on the same head.

AllTheFish's distinct SP2 downstream check now validates the merged PR #6 revision:
[platform run 50532005825](https://github.com/HelaFaye/AllTheFish/actions/runs/50532005825)
passed all four jobs on head 5fba66d43aadab84c48edd080b8a99811621ef56, including 24 two-phase
reads at 27 MHz and 24 at 1 MHz using QEMU pin 79ab3c1a3189337cf761bd5d4b4d9ea1d86e10ff.
The separate HW-747 QEMU pin remains unchanged.

The EXI host's advertised 8 KiB transfer maximum exceeds its 16,384-byte line buffer once the
command prefix and terminator are included. AllTheFish's fixture is at most 1 KiB; add a
focused boundary fix before relying on the advertised maximum. No physical GameCube EXI timing
or electrical qualification follows from these CI results.

## Wiring a board

A device goes on a bus with `-device`, and `esp32s3.pin-link` connects its lines to pins:

```
qemu-system-xtensa -machine esp32s3 -drive file=flash.bin,if=mtd,format=raw \
  -device gd25q32,bus=spi2,id=flash \
  -device esp32s3.pin-link,pin=10,dev=flash,line=ssi-gpio-cs,pull=up
```

`pin-link` properties: `pin`; `dev` (an `id`, or a QOM path); `line` (a named GPIO line,
empty for unnamed) and `n`; `dir=in` (the device follows the pin, the default) or `dir=out`
(the device drives the pin); `open-drain=on` (a 1 releases the pin); `pull=up|down` (a
resistor on the board, also on its own without `dev`); `invert=on`.

A device on an SPI bus is selected by its CS pin, so it works whether the firmware uses
the controller's chip selects (through the GPIO matrix, or the IO_MUX on GPIO9-14) or
toggles a GPIO itself.

A display with touch and an SD card, as gbagate's carrier-touch board wires them:

```
  -device ili9341,bus=spi2,id=lcd \
  -device esp32s3.pin-link,pin=10,dev=lcd,line=ssi-gpio-cs,pull=up \
  -device esp32s3.pin-link,pin=9,dev=lcd,line=dc \
  -device xpt2046,bus=spi2,cs=1,id=touch \
  -device esp32s3.pin-link,pin=16,dev=touch,line=ssi-gpio-cs,pull=up \
  -device esp32s3.pin-link,pin=17,dev=touch,line=penirq,dir=out,open-drain=on,pull=up \
  -drive id=card,if=none,format=raw,file=sd.img \
  -device ssi-sd,bus=spi2,cs=2,id=sd,drive=card \
  -device esp32s3.pin-link,pin=15,dev=sd,line=ssi-gpio-cs,pull=up
```

Devices on one bus need different `cs=` numbers (QEMU's rule); which one is selected is
decided by the pins. Touch from a test: `qom-set /machine/peripheral/touch x 1234`, then
`y`, then `pressed true`. Displays: `screendump` with `device=lcd`. A panel's mounting
differs between modules: `width`/`height`/`x-offset`/`y-offset` (e.g. a 135x240 ST7789 at
52,40), `panel-mirror-x`/`-y`, `panel-bgr`, `panel-inverted`.

I2C devices go on `i2c0`/`i2c1` with their address; inputs are driven with `qom-set`:

```
  -device gt911,bus=i2c0,address=0x5d,id=touch,width=320,height=240 \
  -device esp32s3.pin-link,pin=16,dev=touch,line=int,dir=out \
  -device tdeck-keyboard,bus=i2c0,address=0x55,id=kbd \
  -device gpio-button,pin=0,id=boot,key=b
# qom-set /machine/peripheral/kbd keys "hello\n"
# qom-set /machine/peripheral/boot pressed true
# qom-set /machine/peripheral/knob turn 3          (an encoder: 3 detents)
```

LoRa: radios in different QEMUs hear each other through the air hub:

```
python3 radio/airhub.py --port 7400 [--links links.json] &
qemu-system-xtensa -machine esp32s3 ... \
  -chardev socket,id=air,host=127.0.0.1,port=7400 \
  -device sx1262,bus=spi2,cs=1,id=lora,chardev=air \
  -device esp32s3.pin-link,pin=7,dev=lora,line=ssi-gpio-cs,pull=up \
  -device esp32s3.pin-link,pin=8,dev=lora,line=reset,pull=up \
  -device esp32s3.pin-link,pin=15,dev=lora,line=busy,dir=out \
  -device esp32s3.pin-link,pin=16,dev=lora,line=dio1,dir=out
```

(meshcore-bare-esp32s3's wiring.) Two QEMUs can also share a socket chardev directly
(one `server=on`). `links.json` sets each pair's RSSI, SNR, loss and corruption; see
`radio/airhub.py`.

## Tests

Each patch's qtests are listed, with how to run them, in
[docs/testing.md](../../docs/testing.md); CI runs them with Espressif's own ESP qtests
(`.github/workflows/espressif-qemu.yml`).
