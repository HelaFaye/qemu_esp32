"""Hardware-independent tests for the GB-Link vendor bulk protocol."""
import unittest
from types import SimpleNamespace

from protocol import (
    CMD_GET_FIRMWARE_INFO, parse_firmware_info, validate_vendor_endpoints,
)


class FirmwareInfoTests(unittest.TestCase):
    def test_parses_firmware_info(self):
        info = parse_firmware_info(bytes((CMD_GET_FIRMWARE_INFO, 2, 2, 7, 1, 3)))
        self.assertEqual((info.major, info.minor, info.patch), (2, 2, 7))
        self.assertTrue(info.landing_page_enabled)
        self.assertEqual(info.cable_selection, 3)

    def test_rejects_wrong_length(self):
        with self.assertRaises(ValueError):
            parse_firmware_info(b"\x0f\x02\x02")

    def test_rejects_wrong_command_echo(self):
        with self.assertRaises(ValueError):
            parse_firmware_info(bytes((0x10, 2, 2, 7, 0, 0)))

    def test_rejects_non_boolean_landing_flag(self):
        with self.assertRaises(ValueError):
            parse_firmware_info(bytes((0x0f, 2, 2, 7, 2, 0)))


class EndpointTests(unittest.TestCase):
    @staticmethod
    def endpoint(address, attributes=2, packet_size=64):
        return SimpleNamespace(
            bEndpointAddress=address,
            bmAttributes=attributes,
            wMaxPacketSize=packet_size,
        )

    def test_requires_all_four_bulk_endpoints(self):
        eps = [
            self.endpoint(0x01), self.endpoint(0x81),
            self.endpoint(0x02), self.endpoint(0x82),
        ]
        result = validate_vendor_endpoints(eps)
        self.assertEqual(set(result), {0x01, 0x81, 0x02, 0x82})

    def test_rejects_missing_endpoint(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            validate_vendor_endpoints([self.endpoint(0x01)])

    def test_rejects_non_bulk_endpoint(self):
        eps = [
            self.endpoint(0x01, 3), self.endpoint(0x81),
            self.endpoint(0x02), self.endpoint(0x82),
        ]
        with self.assertRaisesRegex(ValueError, "not bulk"):
            validate_vendor_endpoints(eps)

    def test_rejects_small_packet_size(self):
        eps = [
            self.endpoint(0x01, packet_size=32), self.endpoint(0x81),
            self.endpoint(0x02), self.endpoint(0x82),
        ]
        with self.assertRaisesRegex(ValueError, "max packet"):
            validate_vendor_endpoints(eps)


if __name__ == "__main__":
    unittest.main()
