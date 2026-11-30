#!/usr/bin/env python3
"""MGBA-USB-001: probe GB-Link's vendor-specific bulk USB interface."""
import argparse
import json
import sys
import time

from protocol import (
    VID, PID, IF_VENDOR, EP_COMMAND_OUT, EP_DATA_IN,
    CMD_GET_FIRMWARE_INFO, parse_firmware_info, validate_vendor_endpoints,
)


def emit(record):
    print(json.dumps(record, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="select the GB-Link USB serial string")
    parser.add_argument("--timeout-ms", type=int, default=1500)
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=VID)
    parser.add_argument("--pid", type=lambda x: int(x, 0), default=PID)
    args = parser.parse_args()

    try:
        import usb.core
        import usb.util
    except ImportError:
        emit({"test": "MGBA-USB-001", "result": "ERROR",
              "error": "PyUSB is missing; install firmware/mgba-gblink-usb/requirements.txt"})
        return 2

    dev = usb.core.find(idVendor=args.vid, idProduct=args.pid)
    if dev is None:
        emit({"test": "MGBA-USB-001", "result": "ERROR",
              "error": f"USB device {args.vid:04X}:{args.pid:04X} not found"})
        return 2

    claimed = False
    detached = False
    serial = None
    try:
        try:
            if dev.iSerialNumber:
                serial = usb.util.get_string(dev, dev.iSerialNumber)
        except (usb.core.USBError, ValueError):
            pass
        if args.serial and serial != args.serial:
            raise RuntimeError(
                f"device serial {serial!r} does not match requested {args.serial!r}"
            )

        # Detach before configuration/claim: a bound host driver can otherwise
        # make set_configuration or claim_interface fail with BUSY.
        try:
            if dev.is_kernel_driver_active(IF_VENDOR):
                dev.detach_kernel_driver(IF_VENDOR)
                detached = True
        except (NotImplementedError, AttributeError):
            pass

        dev.set_configuration()
        cfg = dev.get_active_configuration()
        interface = cfg[(IF_VENDOR, 0)]
        endpoints = validate_vendor_endpoints(interface)
        usb.util.claim_interface(dev, IF_VENDOR)
        claimed = True

        # GetFirmwareInfo is read-only. Do not start a link mode or modify
        # persistent settings in this initial vendor-interface bring-up test.
        command = bytes((CMD_GET_FIRMWARE_INFO,))
        tx_count = endpoints[EP_COMMAND_OUT].write(command, timeout=args.timeout_ms)
        if tx_count != len(command):
            raise RuntimeError(f"short command write: {tx_count}/{len(command)}")
        started = time.monotonic()
        response = bytes(endpoints[EP_DATA_IN].read(64, timeout=args.timeout_ms))
        elapsed_ms = round((time.monotonic() - started) * 1000, 3)
        info = parse_firmware_info(response)

        emit({
            "test": "MGBA-USB-001",
            "stage": "vendor_get_firmware_info",
            "result": "PASS",
            "transport": "usb_vendor_bulk",
            "vid": f"{args.vid:04X}",
            "pid": f"{args.pid:04X}",
            "serial": serial,
            "interface": IF_VENDOR,
            "endpoint_command_out": f"0x{EP_COMMAND_OUT:02X}",
            "endpoint_data_in": f"0x{EP_DATA_IN:02X}",
            "endpoint_status_in": "0x81",
            "endpoint_data_out": "0x02",
            "bytes_tx": tx_count,
            "tx_hex": command.hex(),
            "bytes_rx": len(response),
            "rx_hex": response.hex(),
            "firmware": f"{info.major}.{info.minor}.{info.patch}",
            "landing_page_enabled": info.landing_page_enabled,
            "cable_selection": info.cable_selection,
            "elapsed_ms": elapsed_ms,
        })
        return 0
    except Exception as exc:
        emit({"test": "MGBA-USB-001", "result": "FAIL",
              "transport": "usb_vendor_bulk", "error": str(exc)})
        return 1
    finally:
        if claimed:
            try:
                usb.util.release_interface(dev, IF_VENDOR)
            except Exception:
                pass
        if detached:
            try:
                dev.attach_kernel_driver(IF_VENDOR)
            except Exception:
                pass
        usb.util.dispose_resources(dev)


if __name__ == "__main__":
    sys.exit(main())
