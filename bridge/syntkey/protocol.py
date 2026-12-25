"""Version 3 frames fit in the default BLE ATT payload (20 bytes)."""

from dataclasses import dataclass
from enum import IntEnum
import struct

SERVICE_UUID = "758e0001-6ba8-4b9d-a1d4-514a53594e54"
COMMAND_UUID = "758e0002-6ba8-4b9d-a1d4-514a53594e54"
RESPONSE_UUID = "758e0003-6ba8-4b9d-a1d4-514a53594e54"
VERSION = 3
MAX_TEXT = 16
MAX_TASK_TEXT = 1024
KEYS = {"ENTER": 0x28, "ESC": 0x29, "BACKSPACE": 0x2A, "TAB": 0x2B,
        "RIGHT": 0x4F, "LEFT": 0x50, "DOWN": 0x51, "UP": 0x52}


class Op(IntEnum):
    STATUS = 1
    TEXT = 2
    KEY = 3
    RELEASE = 4
    CONTROL = 5
    CHORD = 6


class Result(IntEnum):
    OK = 0
    BAD_FRAME = 1
    BAD_VERSION = 2
    BAD_OPERATION = 3
    BAD_PAYLOAD = 4
    NOT_ARMED = 5
    USB_UNAVAILABLE = 6
    OUTPUT_FAILED = 7
    STALE_ID = 8


def text_chunks(text: str) -> list[bytes]:
    if not 1 <= len(text) <= MAX_TASK_TEXT:
        raise ValueError(f"Text must contain 1–{MAX_TASK_TEXT} characters.")
    if any(not 0x20 <= ord(c) <= 0x7E for c in text):
        raise ValueError("Version 3 supports printable ASCII, without accented characters or newlines.")
    data = text.encode("ascii")
    return [data[i:i + MAX_TEXT] for i in range(0, len(data), MAX_TEXT)]


def encode(op: Op, request_id: int, payload: bytes = b"") -> bytes:
    op = Op(op)
    if not 1 <= request_id <= 65535:
        raise ValueError("Request ID out of range; reconnect.")
    if op == Op.TEXT:
        if not 1 <= len(payload) <= MAX_TEXT or any(not 0x20 <= c <= 0x7E for c in payload):
            raise ValueError("Invalid text chunk.")
    elif op == Op.KEY:
        if len(payload) != 1 or payload[0] not in KEYS.values():
            raise ValueError("Unsupported key.")
    elif op == Op.CONTROL:
        if payload not in (b"\x00", b"\x01"):
            raise ValueError("Control payload must be one byte: 0 or 1.")
    elif op == Op.CHORD:
        if len(payload) != 2 or payload[0] > 15 or not 4 <= payload[1] <= 0x65:
            raise ValueError("Invalid shortcut modifiers or key.")
    elif payload:
        raise ValueError("This command does not accept a payload.")
    return struct.pack("<BBH", VERSION, op, request_id) + payload


@dataclass(frozen=True)
class Response:
    op: Op
    request_id: int
    result: Result
    usb_ready: bool
    armed: bool
    completed: int

    @classmethod
    def decode(cls, data: bytes) -> "Response":
        if len(data) != 7:
            raise ValueError("Invalid BLE response length.")
        version, op, request_id, result, flags, count = struct.unpack("<BBHBBB", data)
        if version != VERSION:
            raise ValueError("Protocol mismatch. Update the client and firmware to protocol v3.")
        if version != VERSION or not op & 0x80 or not request_id or flags & ~3:
            raise ValueError("Invalid BLE response header.")
        return cls(Op(op & 0x7F), request_id, Result(result), bool(flags & 1), bool(flags & 2), count)
