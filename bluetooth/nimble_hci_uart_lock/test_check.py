#!/usr/bin/env python3
"""check.py against made-up objdump output: it passes the wrapped layout and fails each way
the lock can be missing or bypassed.  python3 test_check.py  (or pytest)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check import check_disassembly  # noqa: E402

WRAPPED = """
42013300 <ble_hs_tx_data>:
42013301:\t25 09 00     \tcall8\t42021600 <__wrap_ble_transport_to_ll_acl_impl>
42013400 <ble_hs_hci_cmd_transport>:
42013401:\t25 09 00     \tcall8\t42021630 <__wrap_ble_transport_to_ll_cmd_impl>
42021600 <__wrap_ble_transport_to_ll_acl_impl>:
42021610:\t25 09 00     \tcall8\t4201cb00 <ble_transport_to_ll_acl_impl>
42021630 <__wrap_ble_transport_to_ll_cmd_impl>:
42021640:\t25 09 00     \tcall8\t4201cc00 <ble_transport_to_ll_cmd_impl>
4201cb00 <ble_transport_to_ll_acl_impl>:
4201cc00 <ble_transport_to_ll_cmd_impl>:
"""

UNWRAPPED = """
42013300 <ble_hs_tx_data>:
42013301:\t25 09 00     \tcall8\t4201cb00 <ble_transport_to_ll_acl_impl>
42013400 <ble_hs_hci_cmd_transport>:
42013401:\t25 09 00     \tcall8\t4201cc00 <ble_transport_to_ll_cmd_impl>
4201cb00 <ble_transport_to_ll_acl_impl>:
4201cc00 <ble_transport_to_ll_cmd_impl>:
"""


def test_wrapped_passes():
    assert check_disassembly(WRAPPED) == []


def test_unwrapped_fails():
    errors = check_disassembly(UNWRAPPED)
    assert any("__wrap_ble_transport_to_ll_acl_impl is not in the image" in e for e in errors)
    assert any("ble_hs_tx_data calls ble_transport_to_ll_acl_impl around the lock" in e
               for e in errors)
    assert any("ble_hs_hci_cmd_transport calls ble_transport_to_ll_cmd_impl around the lock" in e
               for e in errors)


def test_one_bypass_fails():
    bypass = WRAPPED + ("42030000 <somewhere_else>:\n"
                        "42030001:\t25 09 00     \tcall8\t4201cb00 <ble_transport_to_ll_acl_impl+0x4>\n")
    assert check_disassembly(bypass) == [
        "somewhere_else calls ble_transport_to_ll_acl_impl around the lock"]


def test_other_transport_fails():
    assert any("not the UART HCI transport" in e for e in check_disassembly(
        "42013300 <ble_hs_tx_data>:\n"))


if __name__ == "__main__":
    for name, f in sorted(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
