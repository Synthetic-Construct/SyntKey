import asyncio
import struct
import unittest
from unittest.mock import AsyncMock

from syntkey.client import BridgeError, DeviceError, Session
from syntkey.protocol import KEYS, Op, Response, Result, encode, text_chunks
from syntkey.workflow import hello


def reply(frame, result=Result.OK, flags=3, completed=None):
    version, op, request_id = struct.unpack("<BBH", frame[:4])
    if completed is None:
        completed = (len(frame) - 4 if op == Op.TEXT else int(op in (Op.KEY, Op.CHORD))) if result == Result.OK else 0
    return struct.pack("<BBHBBB", version, op | 0x80, request_id, result, flags, completed)


class Transport:
    is_connected = True

    def __init__(self):
        self.frames = []
        self.session = Session(self, timeout=0.1)
        self.answer = lambda frame: reply(frame)

    async def write_gatt_char(self, uuid, frame, *, response):
        assert response is True
        self.frames.append(frame)
        await asyncio.sleep(0)
        data = self.answer(frame)
        if data is not None:
            self.session.on_notification(uuid, bytearray(data))


class ProtocolTests(unittest.TestCase):
    def test_control_payload_requires_boolean(self):
        self.assertEqual(encode(Op.CONTROL, 1, b"\x01"), bytes.fromhex("0305010001"))
        for payload in (b"", b"\x02", b"\x01\x00"):
            with self.assertRaises(ValueError):
                encode(Op.CONTROL, 1, payload)

    def test_wire_format(self):
        self.assertEqual(encode(Op.TEXT, 0x1234, b"Hi"), b"\x03\x02\x34\x12Hi")
        response = Response.decode(bytes.fromhex("03823412000302"))
        self.assertEqual(response.completed, 2)
        self.assertTrue(response.usb_ready and response.armed)

    def test_mtu_boundary_and_all_printable_ascii(self):
        text = "".join(chr(i) for i in range(32, 127))
        chunks = text_chunks(text)
        self.assertEqual(b"".join(chunks).decode(), text)
        self.assertTrue(all(len(encode(Op.TEXT, i + 1, chunk)) <= 20 for i, chunk in enumerate(chunks)))

    def test_invalid_text(self):
        for value in ("", "hello\n", "hello\t", "zażółć", "a" * 1025, "a\x7f", "\x00"):
            with self.subTest(value=value[:20]), self.assertRaises(ValueError):
                text_chunks(value)

    def test_malformed_responses(self):
        for data in (b"", bytes.fromhex("01810100000300"), bytes.fromhex("03010100000300"),
                     bytes.fromhex("03810000000300"), bytes.fromhex("03810100000400"),
                     bytes.fromhex("03810100ff0300")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                Response.decode(data)


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.transport = Transport()
        self.session = self.transport.session

    async def test_long_text_is_split_and_acknowledged(self):
        text = "Hello Traveler " * 5
        self.assertEqual(await self.session.type_text(text), len(text))
        self.assertEqual(b"".join(f[4:] for f in self.transport.frames).decode(), text)
        self.assertEqual([int.from_bytes(f[2:4], "little") for f in self.transport.frames], list(range(1, 6)))

    async def test_invalid_suffix_sends_nothing(self):
        with self.assertRaises(ValueError):
            await self.session.type_text("A" * 20 + "ą")
        self.assertEqual(self.transport.frames, [])

    async def test_operations_do_not_interleave(self):
        await asyncio.gather(self.session.type_text("x" * 48), self.session.status())
        self.assertEqual([f[1] for f in self.transport.frames], [2, 2, 2, 1])

    async def test_timeout_preserves_partial_count_and_never_retries(self):
        self.transport.answer = lambda f: reply(f) if len(self.transport.frames) == 1 else None
        with self.assertRaises(BridgeError) as caught:
            await self.session.type_text("x" * 48)
        self.assertEqual(caught.exception.completed, 16)
        self.assertTrue(caught.exception.uncertain)
        with self.assertRaises(BridgeError):
            await self.session.type_text("x")
        self.assertEqual(len(self.transport.frames), 2)

    async def test_write_timeout_is_bounded_too(self):
        async def stalled(*args, **kwargs):
            await asyncio.sleep(10)
        self.transport.write_gatt_char = stalled
        with self.assertRaises(BridgeError):
            await self.session.status()

    async def test_disconnect_while_waiting(self):
        def disconnected(frame):
            self.session.on_disconnect()
        self.transport.answer = disconnected
        with self.assertRaises(BridgeError) as caught:
            await self.session.type_text("Hello Traveler")
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(len(self.transport.frames), 1)

    async def test_rejection_stops_remaining_chunks(self):
        self.transport.answer = lambda f: reply(f, Result.NOT_ARMED, flags=1)
        with self.assertRaises(DeviceError) as caught:
            await self.session.type_text("x" * 48)
        self.assertEqual(caught.exception.completed, 0)
        self.assertEqual(len(self.transport.frames), 1)

    async def test_partial_usb_failure_is_not_reported_as_success(self):
        self.transport.answer = lambda f: reply(f, Result.OUTPUT_FAILED, completed=3)
        with self.assertRaises(DeviceError) as caught:
            await self.session.type_text("Hello Traveler")
        self.assertEqual(caught.exception.completed, 3)
        self.assertTrue(caught.exception.uncertain)

    async def test_wrong_count_is_uncertain(self):
        self.transport.answer = lambda f: reply(f, completed=0)
        with self.assertRaises(BridgeError) as caught:
            await self.session.type_text("Hello Traveler")
        self.assertTrue(caught.exception.uncertain)

    async def test_late_response_cannot_complete_current_request(self):
        await self.session.status()
        def delayed(frame):
            self.session.on_notification(None, bytearray(reply(self.transport.frames[0])))
            return reply(frame)
        self.transport.answer = delayed
        self.assertEqual(await self.session.type_text("Hi"), 2)

    async def test_wrong_operation_and_malformed_response_fail(self):
        self.transport.answer = lambda f: reply(encode(Op.STATUS, 1))
        with self.assertRaises(BridgeError):
            await self.session.type_text("Hi")

    async def test_key_and_release(self):
        await self.session.key("TAB")
        await self.session.release()
        self.assertEqual(self.transport.frames[0][4:], bytes([KEYS["TAB"]]))
        self.assertEqual(len(self.transport.frames[1]), 4)

    async def test_software_control_uses_separate_command(self):
        self.transport.answer = lambda f: reply(f, flags=3 if f[4] else 1)
        self.assertTrue((await self.session.set_control(True)).armed)
        self.assertFalse((await self.session.set_control(False)).armed)
        self.assertEqual([f.hex() for f in self.transport.frames], ["0305010001", "0305020000"])

    async def test_cancellation_poisoned_session(self):
        self.transport.answer = lambda f: None
        task = asyncio.create_task(self.session.type_text("Hi"))
        while not self.transport.frames:
            await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        with self.assertRaises(BridgeError):
            await self.session.type_text("Hi")
        self.assertEqual(len(self.transport.frames), 1)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_operator_must_prepare_host(self):
        session = AsyncMock()
        result = await hello(session, AsyncMock(return_value=False))
        self.assertEqual(result["status"], "cancelled")
        session.type_text.assert_not_called()

    async def test_no_usb_requests_operator_without_typing(self):
        session = AsyncMock()
        session.status.return_value = Response(Op.STATUS, 1, Result.OK, False, False, 0)
        result = await hello(session, AsyncMock(return_value=True))
        self.assertEqual(result["status"], "operator_required")
        session.type_text.assert_not_called()

    async def test_arm_requires_actual_firmware_confirmation(self):
        session = AsyncMock()
        session.status.return_value = Response(Op.STATUS, 1, Result.OK, True, False, 0)
        session.set_control.return_value = Response(Op.CONTROL, 2, Result.OK, True, False, 0)
        result = await hello(session, AsyncMock(return_value=True))
        self.assertEqual(result["status"], "operator_required")
        session.type_text.assert_not_called()

    async def test_software_control_is_enabled_after_operator_confirmation(self):
        session = AsyncMock()
        session.status.return_value = Response(Op.STATUS, 1, Result.OK, True, False, 0)
        session.set_control.return_value = Response(Op.CONTROL, 2, Result.OK, True, True, 0)
        session.type_text.return_value = 14
        result = await hello(session, AsyncMock(side_effect=[True, True, True]))
        session.set_control.assert_awaited_once_with(True)
        self.assertEqual(result["status"], "verified_by_operator")

    async def test_declining_control_does_not_enable_or_type(self):
        session = AsyncMock()
        session.status.return_value = Response(Op.STATUS, 1, Result.OK, True, False, 0)
        result = await hello(session, AsyncMock(side_effect=[True, False]))
        self.assertEqual(result["status"], "cancelled")
        session.set_control.assert_not_called()
        session.type_text.assert_not_called()

    async def test_only_operator_can_verify_screen(self):
        for confirmed in (True, False):
            transport = Transport()
            result = await hello(transport.session, AsyncMock(side_effect=[True, confirmed]))
            self.assertEqual(result["screen_verified"], confirmed)
            self.assertEqual(result["status"], "verified_by_operator" if confirmed else "sent_unverified")
            self.assertEqual(result["host"]["source"], "operator")
            self.assertEqual(result["completed"], 14)

    async def test_usb_failure_routes_back_to_operator(self):
        transport = Transport()
        transport.answer = lambda f: reply(f) if f[1] == Op.STATUS else reply(f, Result.OUTPUT_FAILED, completed=2)
        ask = AsyncMock(return_value=True)
        result = await hello(transport.session, ask)
        self.assertEqual(result["status"], "operator_required")
        self.assertEqual(result["completed"], 2)
        self.assertFalse(result["screen_verified"])
        self.assertEqual(ask.await_count, 1)
