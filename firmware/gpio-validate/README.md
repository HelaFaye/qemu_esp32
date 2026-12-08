# GPIO validation (ESP32-S3 SuperMini)

Known waveforms on the SuperMini's header pins, captured twice: by a real logic analyzer
in PulseView, and by the emulator's ([`la/`](../../la/README.md)). Comparing the two shows
where the emulation's waveforms are wrong; fitting one against the other says what to
correct ([plan, section 4](../../docs/plan.md#4-gpio-waveforms-and-the-logic-analyzer)).

## Wiring (10 channels)

| Analyzer | Pin | Carries |
|---|---|---|
| D0 | GPIO1 | the sync pulse before each segment (5 us) |
| D1 | GPIO2 | 1: delay-timed pulses; 9: pull-up, then pull-down |
| D2 | GPIO3 | 2: a CPU-speed toggle burst; 9: open drain with pull-up |
| D3 | GPIO4 | 3: the interrupt's source (the pad reads its own output: no jumper) |
| D4 | GPIO5 | 3: the interrupt handler's copy of GPIO4 |
| D5 | GPIO6 | 4: LEDC PWM |
| D6 | GPIO7 | 5: an RMT WS2812 frame |
| D7 | GPIO8 | 6: UART1 TX; 7: SPI CS |
| D8 | GPIO9 | 7: SPI SCLK; 8: I2C SCL |
| D9 | GPIO10 | 7: SPI MOSI; 8: I2C SDA |

GND to the board's GND; nothing else. Pull-up resistors are optional: the app enables the
chip's internal pull-ups (about 45 kOhm) on GPIO9/GPIO10 for I2C and on GPIO3 for the open
drain segment. Without external ones (4.7 kOhm to 3V3) those lines' rising edges are slow
(around 1 us with the analyzer's input capacitance): the I2C bytes still decode, but when
comparing, the real rising edges on GPIO3, 9 and 10 in segments 8 and 9 come later than the
emulator's ideal ones. Falling edges and the other segments aren't affected. Check the pin
numbers against your board's silkscreen.

The segments are listed at the top of [`main/main.c`](main/main.c). A pass runs once a
second.

## Capturing the real board

**The image.** CI builds it (`.github/workflows/firmware.yml`, job `gpio-validate`; artifact
`gpio-validate-firmware`), or build it yourself:

```sh
. $IDF_PATH/export.sh                       # ESP-IDF v5.5.6
firmware/gpio-validate/build.sh out
```

`flash.bin` is the whole 4 MB image (bootloader at 0x0, partition table at 0x8000, app at
0x10000; DIO, 80 MHz); `parts/` has the three with `flash_args`; `SHA256SUMS` their hashes.
It doesn't use PSRAM. Checked for the SuperMini HW-747 V0.0.2 (ESP32-S3FH4R2: 4 MB Quad-SPI
flash, 2 MB Quad-SPI PSRAM; pinout: HelaFaye/AllTheFish
`hardware/boards/hw-747-v0.0.2/pinout.json`): GPIO1-10 are all on its outer header (1-7 on
the left side with USB-C at the top, 8-13 on the right).

**Flashing.** Plug in the USB-C. If the port doesn't appear, hold BOOT (GPIO0), press and
release RESET, then release BOOT. Then:

```sh
esptool.py --chip esp32s3 write_flash 0x0 flash.bin
# or, the parts: cd parts && esptool.py --chip esp32s3 write_flash @flash_args
```

(or Espressif's web flasher, https://espressif.github.io/esptool-js/, with `flash.bin` at
0x0.) Press RESET to run it. Its console is the USB-C port (USB Serial/JTAG): at 115200 or
any rate, it prints the pin map, then `gpio-validate: pass N` and `pass N done` every
second.

**The HW-747's cautions** (from its pinout): GPIO3 is a strapping pin. The analyzer's inputs
are high-impedance, so leave nothing on it that drives or pulls it at reset. GPIO1-10 are
3.3 V and not 5 V tolerant; connect the analyzer's ground to GND, and leave 5V and 3V3
unconnected unless the I2C pull-ups below need 3V3. The board's WS2812 (GPIO48) isn't used.

**Capturing.** PulseView: your analyzer at **24 MHz**, at least 30 ms (one pass takes about
15 ms), trigger on **D0 rising**. Run, then File > Save as `real.sr`.

## Capturing the emulated board

```sh
firmware/gpio-validate/capture.py out/flash.bin run      # run/emulated.sr, run/emulated.vcd
```

`run/emulated.sr` opens in PulseView beside the real capture, with the same channel names.
Add `--icount 2` for instruction-counted CPU timing (about 4 ns an instruction, near the
S3's 240 MHz); it runs `-icount shift=2,sleep=off`, so time spent idle jumps to the next
timer instead of following the host clock (with `sleep=on` peripheral edges come out late).
The console prints the pin map first (`D0 = GPIO1: ...`).

## Comparing, and what to correct

```sh
la/la.py compare real.sr run/emulated.sr --map D0=D0,D1=D1,D2=D2,D3=D3,D4=D4,D5=D5,D6=D6,D7=D7,D8=D8,D9=D9 --sync D0
la/la.py fit     real.sr run/emulated.sr --map D0=D0,D1=D1,...,D9=D9 --sync D0 --icount 2
```

Edges are compared within each segment, from its sync pulse. `fit` gives, per channel and
segment, emulated = slope x real + offset:

- **Peripheral-timed segments** (LEDC, RMT, UART, SPI, I2C): slope 1, offset under a
  sample. Anything else is a model bug.
- **Delays**: slope 1.
- **CPU-timed segments** (burst, interrupt latency): `--icount` prints the shift that
  fits.

sigrok's decoders check the content on both captures:
`sigrok-cli -i real.sr -P uart:tx=D7:baudrate=115200`, and likewise `spi`, `i2c`.

## What the emulator puts on the pins today

All nine segments: GPIO writes, delays, interrupts, pulls and open drain, and the
peripherals' pins (UART TX 0035, RMT 0036, LEDC 0037, SPI 0038, I2C 0039). SPI's and I2C's
clock and data are drawn while the analyzer records them, which `capture.py` does.
