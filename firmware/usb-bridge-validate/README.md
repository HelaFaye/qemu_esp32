# USB-001: ESP32-S3 USB Serial/JTAG transport validation

This standalone firmware validates the USB Serial/JTAG console transport used by the
later host-side mGBA bridge. It is deliberately not an RFU implementation and does not
claim to emulate USB scheduling as a real-time GBA clock.

## Build and flash

```sh
cd firmware/usb-bridge-validate
idf.py set-target esp32s3
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

## Protocol

The console accepts newline-terminated ASCII commands:

- `PING <token>` returns a JSON `pong` containing the exact token and sequence.
- `STATS` reports command count, malformed count and uptime.
- `HELP` reports supported commands.

Host validation should send unique tokens, verify exact token preservation and sequence
monotonicity, inject malformed commands, and repeat under sustained traffic. The firmware
is a transport smoke test; the later MGBA-001 firmware will replace this line protocol with
a versioned, length-delimited binary frame carrying sequence numbers and CRC.

USB carries buffered events and payloads. Real-time GBA serial/RFU timing must remain
on the ESP32; host USB scheduling is not a timing source.
