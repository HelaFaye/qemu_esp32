# MGBA-USB-001 — GB-Link vendor USB

This is the host-side probe for the ESP32-S3 GB-Link USB personality. It tests
the **vendor-specific interface 0**, not CDC-ACM and not USB Serial/JTAG.

## Implemented stage: read-only firmware-info exchange

The first stage verifies that the device enumerates with the GB-Link identity,
exposes all four expected bulk endpoints, accepts a command on endpoint 0x01,
and returns the six-byte GetFirmwareInfo response on endpoint 0x82.

| Direction | Endpoint | Meaning |
|---|---:|---|
| Host → device | 0x01 | Command |
| Device → host | 0x81 | 16-bit status |
| Host → device | 0x02 | Link data |
| Device → host | 0x82 | Link data / command reply |

All four endpoints are bulk, with a 64-byte maximum packet size. The device
identity defaults to VID:PID 2FE3:000A. These values are checked against the
pinned GBAGate source at commit
[513fdca5ddd954afc159480417a6ce1bbeb600b2](https://github.com/HelaFaye/gbagate/tree/513fdca5ddd954afc159480417a6ce1bbeb600b2).

The command is exactly one byte: `0F` (GetFirmwareInfo). The response on
endpoint 0x82 is exactly six bytes:

`0F major minor patch landing_page_enabled cable_selection`

The firmware-info command is read-only. This stage deliberately does not send
SetMode, StartHandshake, ConnectLink, Cancel, voltage, LED, or reboot commands.
It therefore does not start a GBA link session or alter persistent settings.

## Run

Install a USB backend (for Linux, commonly libusb-1.0) and Python dependencies:

```sh
python3 -m pip install -r firmware/mgba-gblink-usb/requirements.txt
python3 firmware/mgba-gblink-usb/run.py
```

On Linux, grant the user access to the device with an appropriate udev rule or
run with the necessary USB permissions. If another driver has claimed interface
0, the runner attempts to detach it temporarily and reattach it on exit.

Optional device selection:

```sh
python3 firmware/mgba-gblink-usb/run.py --serial YOUR_DEVICE_SERIAL
```

## Unit tests

```sh
python3 -m unittest discover -s firmware/mgba-gblink-usb -p 'test_*.py' -v
```

These tests validate response parsing and endpoint descriptor checks without
USB hardware. They do not count as a physical USB pass.

## Scope still outstanding

- Exercise endpoint 0x81 status words with a deliberately initiated and then
  cancelled mode, after the safe command probe is proven on the target board.
- Exercise endpoint 0x02 data OUT and endpoint 0x82 data IN with a known
  multiboot test session, driven by mGBA.
- Add the mGBA multiboot adapter once the vendor command/data sequence and
  timing are validated against the real GB-Link firmware.
- Capture USB traffic and correlate the four endpoints with host JSONL events.

A passing read-only probe is a vendor-interface bring-up result, not yet a
successful mGBA multiboot run.
