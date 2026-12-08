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

GND to the board's GND. For the I2C segment, 4.7 kOhm from GPIO9 and GPIO10 to 3V3 (the
internal pull-ups alone make slow edges). Check the pin numbers against your board's
silkscreen.

The segments are listed at the top of [`main/main.c`](main/main.c). A pass runs once a
second.

## Capturing the real board

```sh
. $IDF_PATH/export.sh
firmware/gpio-validate/build.sh out
esptool.py --chip esp32s3 write_flash 0x0 out/flash.bin
```

PulseView: your analyzer at **24 MHz**, at least 30 ms (one pass takes about 15 ms),
trigger on **D0 rising**. Run, then File > Save as `real.sr`.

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

Segments 1, 2, 3 and 9 (GPIO writes, delays, interrupts, pulls and open drain), and
segment 6's UART1 TX (patch 0035). The other peripherals' pins (LEDC, RMT, SPI's clock and
data, I2C) come as each gets waveforms; until then those channels show only the GPIO
writes around them, and `compare` says so.
