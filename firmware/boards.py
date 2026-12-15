"""Boards as QEMU command lines: the chip, its flash, and what the board wires to its pins.

A board is a function returning the -device/-chardev arguments after the machine and flash;
boot() starts QEMU with one and returns a Node whose serial log can be waited on. The
devices come from patches/espressif-qemu (pin-link, sx1262, displays, ...).
"""
import os
import re
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
QEMU = os.environ.get("QEMU_XTENSA", "qemu-system-xtensa")
QEMU_BIOS = os.environ.get("QEMU_BIOS")        # Directory with esp32s3-rom.bin etc.


def link(pin, dev, line, *, out=False, open_drain=False, pull=None):
    a = "esp32s3.pin-link,pin=%d,dev=%s,line=%s" % (pin, dev, line)
    if out:
        a += ",dir=out"
    if open_drain:
        a += ",open-drain=on"
    if pull:
        a += ",pull=" + pull
    return ["-device", a]


def sx1262(nss, reset, busy, dio1, *, bus="spi2", cs=1, air=None, name="lora"):
    args = []
    dev = "sx1262,bus=%s,cs=%d,id=%s" % (bus, cs, name)
    if air:
        args += ["-chardev", "socket,id=%s-air,host=127.0.0.1,port=%d" % (name, air)]
        dev += ",chardev=%s-air" % name
    args += ["-device", dev]
    args += link(nss, name, "ssi-gpio-cs", pull="up")
    args += link(reset, name, "reset", pull="up")
    args += link(busy, name, "busy", out=True)
    args += link(dio1, name, "dio1", out=True)
    return args


# ---------------------------------------------------------------------------------------
# Boards

def meshcore_bare(air=None, **_):
    """mytechnotalent/meshcore-bare-esp32s3: an ESP32-S3 DevKitC and an SX1262 module
    (NSS 7, SCK 5, MISO 3, MOSI 6, DIO1 16, BUSY 15, RESET 8, RXEN 4, TXEN 9)."""
    return "esp32s3", sx1262(nss=7, reset=8, busy=15, dio1=16, air=air)


def esp32s3_devkitc(**_):
    """An ESP32-S3 DevKitC on its own: the chip, its flash, the console on UART0 and USB."""
    return "esp32s3", []


def esp32s3_supermini(imus=0, **_):
    """An ESP32-S3 SuperMini on its own (ESP32-S3FH4R2): 4 MB flash, 2 MB quad PSRAM. Its
    WS2812 LED (GPIO48, Arduino's RGB_BUILTIN) is sent through the RMT, whose frames the
    RMT keeps (/machine/soc/rmt: last-frame, frames).

    imus: how many ICM-45686 IMUs on its I2C (SDA 7, SCL 6), as SlimeVR's SuperMini
    tracker has them: the first at 0x68 (id imu0), the second at 0x69 (imu1). Their
    motion is set at run time (gyro-x/-y/-z in mdps, temperature-mc)."""
    args = ["-m", "2M"]
    for i in range(imus):
        args += ["-device", "icm45686,bus=i2c0,address=0x%x,id=imu%d" % (0x68 + i, i)]
    return "esp32s3", args


def power_domain(name, *devices, pin=None):
    """Parts on their own supply (patch 0011), after them on the command line: switched
    by the firmware through pin (a regulator's enable) if given, and by a test with
    Node.part_power(name, on)."""
    args = ["-device", "power-domain,id=%s,devices=%s%s" % (name, ":".join(devices),
                                                          ",switched=on" if pin is not None else "")]
    if pin is not None:
        args += link(pin, name, "enable")
    return args


def bus_noise(name, *devices, ber=0.0, nack=0.0, burst=1, seed=1):
    """Errors on parts' wires (patch 0012), after them on the command line: bit flips on
    SPI and I2C at ber (per bit, each way), lost I2C ACKs at nack (per addressing),
    burst bits per error. Change at run time with Node.noise(name, ber=, nack=)."""
    return ["-device", "bus-noise,id=%s,devices=%s,ber=%g,nack=%g,burst=%d,seed=%d" %
            (name, ":".join(devices), ber, nack, burst, seed)]


def pin_glitch(name, pin, rate=0.0, width_us=1, seed=1):
    """Short pulses pulling an input low (patch 0012): noise, bounce. rate: a second, at
    random; Node.glitch(name, rate=) to change it, Node.glitch(name, pulse=True) for one."""
    return ["-device", "pin-glitch,id=%s,rate=%g,width-us=%d,seed=%d" % (name, rate, width_us, seed)] + \
        link(pin, name, "out", out=True, open_drain=True, pull="up")


def button(name, pin, key=None):
    return ["-device", "gpio-button,pin=%d,id=%s%s" % (pin, name, ",key=" + key if key else "")]


def t_deck(air=None, sd=None, **_):
    """LilyGO T-Deck (ESP32-S3, 16 MB flash, 8 MB PSRAM): a 320x240 ST7789 on SPI (CS 12,
    DC 11, backlight 42), an SX1262 (CS 9, RST 17, BUSY 13, DIO1 45) and a microSD (CS 39) on
    the same SPI2 pins (SCK 40, MOSI 41, MISO 38); I2C (SDA 18, SCL 8): the keyboard's
    ESP32-C3 (0x55) and a GT911 (0x5D, INT 16); the trackball (up 3, down 15, left 1,
    right 2, click 0); BOOT is GPIO0 too. examples/UnitTest/utilities.h."""
    args = ["-m", "8M", "-device", "st7789,bus=spi2,cs=0,id=lcd"]
    args += link(12, "lcd", "ssi-gpio-cs", pull="up") + link(11, "lcd", "dc") + link(42, "lcd", "backlight")
    args += sx1262(nss=9, reset=17, busy=13, dio1=45, cs=1, air=air)
    if sd:
        args += ["-drive", "id=sdcard,if=none,format=raw,file=" + sd,
                 "-device", "ssi-sd,bus=spi2,cs=2,id=sd,drive=sdcard"]
        args += link(39, "sd", "ssi-gpio-cs", pull="up")
    else:
        args += ["-device", "esp32s3.pin-link,pin=39,pull=up"]          # The card slot, empty
    args += ["-device", "tdeck-keyboard,bus=i2c0,address=0x55,id=kbd",
             "-device", "gt911,bus=i2c0,address=0x5d,id=touch,width=320,height=240"]
    args += link(16, "touch", "int", out=True)
    for name, pin, key in [("ball_up", 3, "up"), ("ball_down", 15, "down"), ("ball_left", 1, "left"),
                           ("ball_right", 2, "right"), ("ball_click", 0, "ret")]:
        args += button(name, pin, key)
    # BOARD_POWERON (GPIO10) switches the peripherals' supply; the firmware raises it first
    args += power_domain("periph_pwr", "lcd", "lora", "kbd", "touch", *(["sd"] if sd else []), pin=10)
    return "esp32s3", args


# HelaFaye/gbagate's boards, from its port/esp32s3/board.h at firmware/gbagate/COMMIT.
# Shared by all: the SPI bus (SCK 12, MOSI 11, MISO 13) and the GBA link port (SC 4,
# SD 5, SI 6, SO 7: bit-banged, no part on it here). Not emulated: the WS2812 (RMT), the
# link partner (a GBA), infrared. Its keys, as ui_input.h numbers them:
GBAGATE_KEYS = ["up", "down", "left", "right", "a", "b", "select", "l", "r", "start"]

# Each board's pins, as board.h has them (its PIN_ names without PIN_). A test with a
# gbagate checkout passes gbagate_pins()'s instead (pins=), so a pin board.h moves
# moves here too; these are what it had at COMMIT.
GBAGATE_PINS = {
    "devkit": dict(LCD_CS=14, LCD_DC=21, SD_CS=10, ENC_A=15, ENC_B=16, ENC_SW=35,
                   BTN_UP=15, BTN_DOWN=16, BTN_LEFT=17, BTN_RIGHT=18, BTN_A=35, BTN_B=36,
                   BTN_SELECT=37, BTN_START=38, BTN_L=39, BTN_R=40),
    "supermini": dict(LCD_CS=10, LCD_DC=48, SD_CS=3),
    "carrier-touch": dict(LCD_CS=10, LCD_DC=9, LCD_BL=21, SD_CS=15, EXP_INT=36,
                          TOUCH_CS=16, TOUCH_IRQ=17),
    "carrier-knob": dict(LCD_CS=10, LCD_DC=9, LCD_BL=21, SD_CS=15, EXP_INT=36,
                         ENC_A=16, ENC_B=17, ENC_SW=33, BTN_A=34, BTN_B=35),
}
GBAGATE_MACROS = {"devkit": "BOARD_DEVKIT", "supermini": "BOARD_SUPERMINI",
                  "carrier-touch": "BOARD_CARRIER_TOUCH", "carrier-knob": "BOARD_CARRIER_KNOB"}


def gbagate_pins(src, board):
    """board's pins from a gbagate checkout's port/esp32s3/board.h, through the C
    preprocessor (as gbagate's own qemu/accurate_boot.py reads them): every PIN_ name it
    defines for the board, without the PIN_; a pin the board doesn't have (-1) left out."""
    import re
    import subprocess
    inc = os.path.join(src, "port", "esp32s3")
    names = sorted(set(re.findall(r"#define\s+PIN_([A-Z0-9_]+)", open(os.path.join(inc, "board.h")).read())))
    text = "#define %s 1\n#include \"board.h\"\n" % GBAGATE_MACROS[board]
    text += "".join("#ifdef PIN_%s\npin %s PIN_%s\n#endif\n" % (n, n, n) for n in names)
    out = subprocess.run(["cc", "-E", "-P", "-I", inc, "-x", "c", "-"], input=text,
                         capture_output=True, text=True, check=True).stdout
    pins = {}
    for line in out.splitlines():
        f = line.split(None, 2)
        if len(f) == 3 and f[0] == "pin":
            try:
                v = int(eval(f[2], {}, {}))     # The preprocessor's arithmetic, e.g. (-1)
            except Exception:
                continue
            if v >= 0:
                pins[f[1]] = v
    return pins


def _pins(board, pins):
    p = dict(GBAGATE_PINS[board])
    p.update(pins or {})
    return p


def _gbagate_st7735(cs, dc):
    """The 1.44" 128x128 ST7735 module (BGR, its glass at 2,3)."""
    return ["-device", "st7735,bus=spi2,id=lcd,width=128,height=128,x-offset=2,y-offset=3,panel-bgr=on"] + \
        link(cs, "lcd", "ssi-gpio-cs", pull="up") + link(dc, "lcd", "dc")


def _sd(cs, card, n=2):
    """A micro SD slot on SPI2: card a raw image, or the slot empty."""
    if not card:
        return ["-device", "esp32s3.pin-link,pin=%d,pull=up" % cs]
    return ["-drive", "id=card,if=none,format=raw,file=%s" % card,
            "-device", "ssi-sd,bus=spi2,cs=%d,id=sd,drive=card" % n] + link(cs, "sd", "ssi-gpio-cs", pull="up")


def encoder(name, a, b):
    """A rotary encoder on two pins (qom-set turn N: N detents)."""
    return ["-device", "gpio-button,encoder=on,pin=%d,pin-b=%d,id=%s" % (a, b, name)]


def gbagate_devkit(card=None, input="encoder", pins=None, **_):
    """gbagate on a 44-pin ESP32-S3 DevKitC: the ST7735 (CS 14, D/C 21), a micro SD
    (CS 10), and its input: an encoder on 15/16 ("knob") with its switch on 35 (btn_a),
    gbagate's default (settings.c), plus the other switches; or input="buttons", all ten
    switches to ground on their own pins (up 15, down 16, left 17, right 18, A 35, B 36,
    select 37, start 38, L 39, R 40), ids btn_<key>. pins: board.h's (gbagate_pins())."""
    p = _pins("devkit", pins)
    args = ["-m", "8M"] + _gbagate_st7735(p["LCD_CS"], p["LCD_DC"]) + _sd(p["SD_CS"], card, n=1)
    keys = {k: p["BTN_" + k.upper()] for k in GBAGATE_KEYS}                   # 16 MB flash, 8 MB PSRAM
    if input == "encoder":
        args += encoder("knob", p["ENC_A"], p["ENC_B"])
        keys = {k: v for k, v in keys.items() if v not in (p["ENC_A"], p["ENC_B"])}
    for key, pin in keys.items():
        args += button("btn_" + key, pin)
    return "esp32s3", args


def gbagate_supermini(card=None, pins=None, **_):
    """gbagate on an ESP32-S3 Supermini (14 usable pins): the ST7735 (CS 10, D/C 48), a
    micro SD (CS 3), and its switches on an MCP23017 at 0x21 on I2C0 (SDA 1, SCL 2), one
    per input in ui_input.h's order (GPA0 up ... GPB1 start), polled: ids btn_<key>."""
    p = _pins("supermini", pins)
    args = ["-m", "2M"] + _gbagate_st7735(p["LCD_CS"], p["LCD_DC"]) + _sd(p["SD_CS"], card, n=1)
    args += ["-device", "mcp23017,bus=i2c0,address=0x21,id=buttons"]          # 4 MB flash, 2 MB PSRAM
    for n, key in enumerate(GBAGATE_KEYS):
        args += ["-device", "gpio-button,dev=buttons,line=in,n=%d,id=btn_%s" % (n, key)]
    return "esp32s3", args


def _gbagate_carrier(card, p):
    """What both carriers have (doc/CARRIER.md): an ILI9341 320x240 (CS 10, D/C 9,
    backlight 21; its reset on 18 is a pin the model doesn't have), a micro SD (CS 15),
    and the Battle Chip board's two MCP23017s on I2C0 (SDA 1, SCL 2) with their
    interrupts on GPIO36, shared (open drain)."""
    args = ["-m", "2M"]                                                       # On a Supermini: 2 MB PSRAM
    args += ["-device", "ili9341,bus=spi2,id=lcd"]
    args += link(p["LCD_CS"], "lcd", "ssi-gpio-cs", pull="up") + link(p["LCD_DC"], "lcd", "dc") + \
        link(p["LCD_BL"], "lcd", "backlight")
    args += _sd(p["SD_CS"], card)
    args += ["-device", "mcp23017,bus=i2c0,address=0x20,id=exp0",
             "-device", "mcp23017,bus=i2c0,address=0x21,id=exp1"]
    args += link(p["EXP_INT"], "exp0", "inta", out=True, open_drain=True, pull="up")
    args += link(p["EXP_INT"], "exp1", "inta", out=True, open_drain=True, pull="up")
    return args


def t_display_s3(**_):
    """LilyGO T-Display-S3 (ESP32-S3, 16 MB flash, 8 MB octal PSRAM): a 170x320 ST7789 on an
    8-bit parallel bus, driven by LCD_CAM (patch 0017; D0-D7 39-42/45-48, WR 8, RD 9:
    LCD_CAM's own bus here), CS 6, D/C 7, backlight 38, its glass at column 35 of the
    controller's 240; the LCD's supply switched by GPIO15 (PIN_POWER_ON); buttons on 0
    (BOOT) and 14. examples/factory/pin_config.h at firmware/t-display-s3/COMMIT."""
    args = ["-m", "8M", "-global", "ssi_psram.is_octal=on",
            "-device", "st7789,bus=lcd,id=lcd,width=170,height=320,x-offset=35"]
    args += link(6, "lcd", "ssi-gpio-cs", pull="up") + link(7, "lcd", "dc") + link(38, "lcd", "backlight")
    args += power_domain("lcd_pwr", "lcd", pin=15)
    args += button("btn_boot", 0) + button("btn_key", 14)
    return "esp32s3", args


def gbagate_carrier_touch(card=None, pins=None, **_):
    """gbagate's touch carrier: the carrier (above), and an XPT2046 on the panel (CS 16,
    PENIRQ 17). Its own check, which also presses the touch and reads the glass, is
    firmware/gbagate/check.sh."""
    p = _pins("carrier-touch", pins)
    args = _gbagate_carrier(card, p)
    args += ["-device", "xpt2046,bus=spi2,cs=1,id=touch"]
    args += link(p["TOUCH_CS"], "touch", "ssi-gpio-cs", pull="up")
    args += link(p["TOUCH_IRQ"], "touch", "penirq", out=True, open_drain=True, pull="up")
    return "esp32s3", args


def gbagate_carrier_knob(card=None, pins=None, **_):
    """gbagate's knob carrier: the carrier (above), and the panel module's encoder (16,
    17) with its switch (33) and two keys (A 34, B 35). gbagate doesn't build it yet (its
    keys have no switch map)."""
    p = _pins("carrier-knob", pins)
    args = _gbagate_carrier(card, p)
    args += encoder("knob", p["ENC_A"], p["ENC_B"]) + button("btn_enc", p["ENC_SW"]) + \
        button("btn_a", p["BTN_A"]) + button("btn_b", p["BTN_B"])
    return "esp32s3", args


def from_kicad(path, sd=None, **_):
    """A board read from a KiCad design (.kicad_pcb or netlist): kicad/kiboard.py. sd: a
    raw image for the design's SD socket, if it has one."""
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "kicad"))
    import kiboard
    b = kiboard.board_from(path)
    if not b.machine:
        raise ValueError("%s: nothing to emulate:\n%s" % (path, b.report()))
    args = list(b.args)
    if sd:
        for i, a in enumerate(args):
            if a.startswith("ssi-sd,"):
                args[i] = a + ",drive=kicad_sd"
                args += ["-drive", "id=kicad_sd,if=none,format=raw,file=" + sd]
                break
    return b.machine, args


# Boards whose flash is fixed by their module: an image built for a bigger chip fails on
# them as it would on the real board (spi_flash: "Detected size ... smaller than the size
# in the binary image header"). Others (a DevKitC: N8, N16, N32R8...) follow the image.
BOARD_FLASH = {
    "esp32s3-supermini": 4 << 20,              # ESP32-S3FH4R2
}

# The image sizes the esp32s3 machine takes (esp32s3_init_spi_flash: a w25x16, gd25q32,
# gd25q64 or is25lp128)
FLASH_SIZES = (2 << 20, 4 << 20, 8 << 20, 16 << 20)


def image_flash_size(data):
    """The flash size a merged image's bootloader header asks for, in bytes, or None. The
    S3's bootloader is at 0: magic 0xE9, then byte 3's high nibble (0: 1 MB, 1: 2 MB,
    2: 4 MB, 3: 8 MB, 4: 16 MB, ...)."""
    if len(data) < 4 or data[0] != 0xE9:
        return None
    code = data[3] >> 4
    return (1 << 20) << code if code <= 7 else None


def flash_chip_size(data, size=None):
    """The emulated chip's size for an image: size if given (bytes, or "8MB"), else what
    its header asks for; at least 4 MB and the image's length."""
    if isinstance(size, str):
        m = re.fullmatch(r"(\d+)\s*MB", size.strip(), re.I)
        if not m:
            raise ValueError("flash_size %r: give bytes or e.g. '8MB'" % size)
        size = int(m.group(1)) << 20
    if size is None:
        size = max(4 << 20, image_flash_size(data) or 0)
        while size < len(data):
            size *= 2
    if size not in FLASH_SIZES:
        raise ValueError("flash size %d: QEMU's flash is 2, 4, 8 or 16 MB" % size)
    if len(data) > size:
        raise ValueError("image is %d bytes, more than the %d MB flash" % (len(data), size >> 20))
    return size


BOARDS = {
    "esp32s3-devkitc": esp32s3_devkitc,
    "esp32s3-supermini": esp32s3_supermini,
    "meshcore-bare": meshcore_bare,
    "t-deck": t_deck,
    "t-display-s3": t_display_s3,
    "gbagate-devkit": gbagate_devkit,
    "gbagate-supermini": gbagate_supermini,
    "gbagate-carrier-touch": gbagate_carrier_touch,
    "gbagate-carrier-knob": gbagate_carrier_knob,
}


class Node:
    def __init__(self, name, proc, log_path, qmp_path=None):
        self.name, self.proc, self.log_path = name, proc, log_path
        self.qmp_path = qmp_path or log_path[:-4] + "-qmp.sock"
        self.uart_ports = {}
        self._qmp = None

    def uart(self, n, timeout=30):
        """A socket on UART n (boot(..., uartN=port)): what the firmware writes to it
        comes out, what's sent goes in. Nodelay, like QEMU's end."""
        import socket
        end = time.time() + timeout
        while True:
            try:
                s = socket.create_connection(("127.0.0.1", self.uart_ports[n]), timeout=2)
                break
            except OSError:
                if time.time() > end or self.proc.poll() is not None:
                    raise
                time.sleep(0.2)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return s

    def log(self):
        """UART0 and the USB serial (the console is on one or the other)."""
        out = ""
        for p in (self.log_path, self.log_path[:-4] + "-usb.log"):
            try:
                with open(p, errors="replace") as f:
                    out += f.read()
            except OSError:
                pass
        return out

    def wait_for(self, pattern, timeout=60, after=0):
        """The first match of a regex in the serial log, or None after timeout; with
        after=n, the next one once there are more than n (n from count(), before what
        should cause it)."""
        rx = re.compile(pattern)
        end = time.time() + timeout
        while time.time() < end:
            found = list(rx.finditer(self.log()))
            if len(found) > after:
                return found[after]
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        return None

    def count(self, pattern):
        return len(re.findall(pattern, self.log()))

    def qemu_output(self):
        """What QEMU itself printed (errors when it wouldn't start)."""
        try:
            with open(self.log_path[:-4] + "-qemu.log", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def qmp(self, command, **arguments):
        """One QMP command on the node's monitor socket; its "return". The connection
        stays open between commands (a test that captures the screen or presses a key
        at every step makes many), and is opened again if QEMU dropped it."""
        import json
        for attempt in (0, 1):
            try:
                if self._qmp is None:
                    import socket
                    sock = socket.socket(socket.AF_UNIX)
                    sock.connect(self.qmp_path)
                    f = sock.makefile("rw")
                    json.loads(f.readline())                 # Greeting
                    self._qmp = (sock, f)
                    self._qmp_send("qmp_capabilities", {})
                r = self._qmp_send(command, arguments)
                break
            except (OSError, ValueError):
                self._qmp_close()
                if attempt:
                    raise
        if "error" in r:
            raise RuntimeError(r["error"])
        return r["return"]

    def _qmp_send(self, command, arguments):
        import json
        f = self._qmp[1]
        f.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
        f.flush()
        while True:
            line = f.readline()
            if not line:
                raise OSError("QMP closed")
            r = json.loads(line)
            if "return" in r or "error" in r:        # Events in between are skipped
                return r

    def _qmp_close(self):
        if self._qmp:
            try:
                self._qmp[0].close()
            except OSError:
                pass
        self._qmp = None

    def screendump(self, path, device="lcd"):
        """A display's glass as a PPM file; (width, height, rgb bytes)."""
        self.qmp("screendump", filename=path, device=device)
        data = open(path, "rb").read()
        parts = data.split(b"\n", 3)
        w, h = map(int, parts[1].split())
        return w, h, parts[3]

    # -- The supply (patch 0010: RTC_CNTL's vdd-mv; the S3) ---------------------------

    RTC_CNTL = "/machine/soc/rtc_cntl"

    def set_vdd(self, mv):
        """The chip's supply, in millivolts (3300 normally). Below the brown-out
        detector's threshold (2440, ESP-IDF's default level) the detector trips: ESP-IDF
        reports it and restarts, again while it stays low; below 1800 the chip is off,
        and coming back is a power-on reset."""
        self.qmp("qom-set", path=self.RTC_CNTL, property="vdd-mv", value=int(mv))

    def vdd(self):
        return self.qmp("qom-get", path=self.RTC_CNTL, property="vdd-mv")

    def brownout(self, mv=2300, seconds=0.05, nominal=3300):
        """A dip to mv for a while (wall-clock time), then back to nominal."""
        self.set_vdd(mv)
        time.sleep(seconds)
        self.set_vdd(nominal)

    def power_cut(self, seconds=0.1, nominal=3300):
        """The supply gone (a pulled cable, a dead battery), then back: a power-on reset.
        Flash keeps what was written before the cut."""
        self.brownout(0, seconds, nominal)

    def part_power(self, domain, on=True):
        """Switch a power domain (boards.power_domain): off, its parts leave their buses;
        on again, they start from their power-on state."""
        self.qmp("qom-set", path="/machine/peripheral/" + domain, property="on", value=bool(on))

    def noise(self, name, ber=None, nack=None):
        """Set a bus_noise's rates; returns its counters (errors injected so far)."""
        path = "/machine/peripheral/" + name
        if ber is not None:
            self.qmp("qom-set", path=path, property="ber", value="%g" % ber)
        if nack is not None:
            self.qmp("qom-set", path=path, property="nack", value="%g" % nack)
        return {k: self.qmp("qom-get", path=path, property=k) for k in ("flips", "nacks")}

    def glitch(self, name, rate=None, pulse=False):
        """Set a pin_glitch's rate, or fire one pulse now; returns how many so far."""
        path = "/machine/peripheral/" + name
        if rate is not None:
            self.qmp("qom-set", path=path, property="rate", value="%g" % rate)
        if pulse:
            self.qmp("qom-set", path=path, property="pulse", value=True)
        return self.qmp("qom-get", path=path, property="count")

    def stop(self, timeout=10):
        """End QEMU in order: SIGTERM, so its exit notifiers run (the logic analyzer's
        la-file is flushed and closed by one; a SIGKILL loses what's still buffered).
        Killed only if it hasn't gone after timeout seconds."""
        self._qmp_close()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def _uart_arg(listen=None, connect=None):
    if listen:
        return "tcp:127.0.0.1:%d,server=on,wait=off,nodelay=on" % listen
    if connect:
        return "tcp:127.0.0.1:%d,nodelay=on" % connect
    return "null"


def _wifi_args(wifi):
    """-nic for an access point (patch 0019): wifi=True, or a dict: ssid (the open
    network's name, "Open Wifi" by default), mac (the chip's), hostfwd (a list of
    "udp::HOSTPORT-:GUESTPORT" / "tcp::..." to reach the board from the host)."""
    if not wifi:
        return ["-nic", "none"]
    opts = wifi if isinstance(wifi, dict) else {}
    nic = "user,model=esp32_wifi"
    if opts.get("mac"):
        nic += ",mac=" + opts["mac"]
    for fwd in opts.get("hostfwd", ()):
        nic += ",hostfwd=" + fwd
    args = ["-nic", nic]
    if opts.get("ssid"):
        args += ["-global", "esp32_wifi.ssid=" + opts["ssid"]]
    return args


def boot(board, flash, workdir, name="node", hci=None, uart1=None, uart2=None, usb=None,
         wifi=None, no_reboot=False, flash_size=None, extra=(), **opts):
    """Boot flash (a merged image) on a board. UART0 goes to <workdir>/<name>.log, the
    USB serial (plugged in) to <name>-usb.log. UART1 and UART2: uart1=/uart2= a TCP port
    QEMU listens on, for a test to connect to (Node.uart(n)); or hci: a TCP port UART1
    connects to (a virtual Bluetooth controller); else nothing on them. usb=: the USB
    serial on a TCP port instead of its log (Node.uart("usb")). TCP serial ports
    are nodelay: a protocol's few bytes each way would otherwise wait 25-50 ms each on
    Nagle and delayed ACKs. wifi: an access point for the S3's Wi-Fi (_wifi_args); its
    network is QEMU's user-mode one (DHCP; the host is 10.0.2.2). no_reboot: a reset
    (a panic's, the watchdog's, esp_restart()) ends QEMU instead, so a test that
    expects none fails at once rather than watching the firmware boot again. flash_size:
    the emulated chip's size (bytes, or "4MB"/"8MB"/"16MB"); by default the board's own
    (BOARD_FLASH), else what the image's header asks for (flash_chip_size)."""
    if board.startswith("kicad:"):
        machine, devices = from_kicad(board[len("kicad:"):], **opts)
    else:
        machine, devices = BOARDS[board](**opts)
    log = os.path.join(workdir, name + ".log")
    for old in (log, log[:-4] + "-usb.log", log[:-4] + "-qemu.log"):
        if os.path.exists(old):
            os.remove(old)                     # A previous run's: wait_for would match it
    img = os.path.join(workdir, name + "-flash.bin")
    with open(flash, "rb") as src:
        data = src.read()                      # Each node its own flash (NVS: its identity)
    size = flash_chip_size(data, BOARD_FLASH.get(board) if flash_size is None else flash_size)
    with open(img, "wb") as dst:
        dst.write(data + b"\xff" * (size - len(data)))
    args = [QEMU, "-machine", machine, "-display", "none", "-monitor", "none"] + _wifi_args(wifi) + [
            "-drive", "file=%s,if=mtd,format=raw" % img,
            "-serial", "file:" + log,
            "-serial", _uart_arg(uart1, hci),
            "-serial", _uart_arg(uart2),
            "-serial", _uart_arg(usb) if usb else "file:" + log[:-4] + "-usb.log"]
    qmp = log[:-4] + "-qmp.sock"
    if len(qmp.encode()) >= 100:                   # Unix socket paths: under 108 bytes
        import tempfile
        qmp = os.path.join(tempfile.mkdtemp(prefix="qmp-"), name + ".sock")
    args += ["-qmp", "unix:%s,server=on,wait=off" % qmp]
    if QEMU_BIOS:
        args += ["-L", QEMU_BIOS]
    if no_reboot:
        args += ["-no-reboot"]
    args += devices + list(extra)                  # e.g. ["-gdb", "tcp::1234"]
    with open(os.path.join(workdir, name + "-qemu.txt"), "w") as f:
        f.write(" ".join(args) + "\n")
    node_ports = {1: uart1, 2: uart2, "usb": usb}
    proc = subprocess.Popen(args, stdout=open(os.path.join(workdir, name + "-qemu.log"), "w"),
                            stderr=subprocess.STDOUT)
    node = Node(name, proc, log, qmp)
    node.uart_ports = {n: p for n, p in node_ports.items() if p}
    return node
