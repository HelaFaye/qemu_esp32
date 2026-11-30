"""GB-Link vendor-interface protocol primitives (not CDC framing)."""
from dataclasses import dataclass

VID = 0x2FE3
PID = 0x000A
IF_VENDOR = 0
EP_COMMAND_OUT = 0x01
EP_STATUS_IN = 0x81
EP_DATA_OUT = 0x02
EP_DATA_IN = 0x82
EP_MAX_PACKET = 64

CMD_GET_FIRMWARE_INFO = 0x0F
FIRMWARE_INFO_LENGTH = 6


@dataclass(frozen=True)
class FirmwareInfo:
    major: int
    minor: int
    patch: int
    landing_page_enabled: bool
    cable_selection: int


def parse_firmware_info(payload: bytes) -> FirmwareInfo:
    """Validate the six-byte GetFirmwareInfo response from bulk IN 0x82."""
    data = bytes(payload)
    if len(data) != FIRMWARE_INFO_LENGTH:
        raise ValueError(
            f"GetFirmwareInfo response must be {FIRMWARE_INFO_LENGTH} bytes; "
            f"received {len(data)}"
        )
    if data[0] != CMD_GET_FIRMWARE_INFO:
        raise ValueError(
            f"unexpected response command 0x{data[0]:02X}; "
            f"expected 0x{CMD_GET_FIRMWARE_INFO:02X}"
        )
    if data[4] not in (0, 1):
        raise ValueError(f"invalid landing-page flag {data[4]}")
    return FirmwareInfo(
        major=data[1],
        minor=data[2],
        patch=data[3],
        landing_page_enabled=bool(data[4]),
        cable_selection=data[5],
    )


def validate_vendor_endpoints(interface) -> dict[int, object]:
    """Return the four required bulk endpoints, rejecting descriptor drift."""
    found = {}
    for ep in interface:
        address = int(ep.bEndpointAddress)
        transfer_type = int(ep.bmAttributes) & 0x03
        if address in (EP_COMMAND_OUT, EP_STATUS_IN, EP_DATA_OUT, EP_DATA_IN):
            if transfer_type != 0x02:
                raise ValueError(
                    f"endpoint 0x{address:02X} is not bulk (attributes "
                    f"0x{int(ep.bmAttributes):02X})"
                )
            if int(ep.wMaxPacketSize) < EP_MAX_PACKET:
                raise ValueError(
                    f"endpoint 0x{address:02X} max packet is "
                    f"{int(ep.wMaxPacketSize)}, expected at least {EP_MAX_PACKET}"
                )
            found[address] = ep
    missing = sorted(set((EP_COMMAND_OUT, EP_STATUS_IN, EP_DATA_OUT, EP_DATA_IN)) - set(found))
    if missing:
        formatted = ", ".join(f"0x{x:02X}" for x in missing)
        raise ValueError(f"vendor interface is missing endpoint(s): {formatted}")
    return found
