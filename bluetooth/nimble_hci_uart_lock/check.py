#!/usr/bin/env python3
"""Check that a firmware's NimBLE UART HCI transport takes one sender at a time.

ESP-IDF's UART HCI transport (nimble/transport/uart_ll/src/hci_uart.c) has room for one
outbound packet and asserts at line 208 when a second sender finds it taken; a notification
from an application task meeting a host-task HCI command was enough to abort node0 in
CI (meshcore-bare, workflow run 51494947981, attempt 1). nimble_hci_uart_lock.c wraps both
submission functions in a mutex. This reads the linked ELF and fails unless:
  - __wrap_ble_transport_to_ll_{acl,cmd}_impl are in the image, and
  - every call to ble_transport_to_ll_{acl,cmd}_impl comes from its wrapper
    (so nothing reaches the transport around the lock).

    check.py FIRMWARE.elf
Uses xtensa-esp32s3-elf-objdump: $OBJDUMP, else PlatformIO's toolchain-xtensa-esp-elf.
"""
import glob
import os
import re
import subprocess
import sys

TARGETS = ("ble_transport_to_ll_acl_impl", "ble_transport_to_ll_cmd_impl")


def objdump():
    if os.environ.get("OBJDUMP"):
        return os.environ["OBJDUMP"]
    found = sorted(glob.glob(os.path.expanduser(
        "~/.platformio/packages/toolchain-xtensa-esp*/bin/xtensa-esp32s3-elf-objdump")))
    if not found:
        sys.exit("check: no xtensa-esp32s3-elf-objdump (set OBJDUMP)")
    return found[0]


def calls(disassembly):
    """(calling function, called function) for each direct call."""
    func = None
    for line in disassembly.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:$", line)
        if m:
            func = m.group(1)
            continue
        m = re.search(r"\scall[x]?(?:0|4|8|12)\s+[0-9a-f]+ <([^>+]+)(?:\+0x[0-9a-f]+)?>", line)
        if m and func:
            yield func, m.group(1)


def check(elf):
    out = subprocess.run([objdump(), "-d", elf], check=True, capture_output=True, text=True).stdout
    return check_disassembly(out)


def check_disassembly(out):
    """Errors found in objdump -d output (empty: the lock is in every path)."""
    defined = set(re.findall(r"^[0-9a-f]+ <([^>]+)>:$", out, re.M))
    errors = []
    for t in TARGETS:
        if "__wrap_" + t not in defined:
            errors.append("__wrap_%s is not in the image (nimble_hci_uart_lock not linked)" % t)
        if t not in defined:
            errors.append("%s is not in the image (not the UART HCI transport?)" % t)
    callers = {t: set() for t in TARGETS}
    for func, callee in calls(out):
        if callee in callers:
            callers[callee].add(func)
    for t in TARGETS:
        for func in sorted(callers[t] - {"__wrap_" + t}):
            errors.append("%s calls %s around the lock" % (func, t))
        if "__wrap_" + t not in callers[t] and "__wrap_" + t in defined:
            errors.append("__wrap_%s does not call %s" % (t, t))
    return errors


def main():
    errors = check(sys.argv[1])
    for e in errors:
        print("check: FAIL: " + e)
    if not errors:
        print("check: ok: every UART HCI transport submission goes through the lock")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
