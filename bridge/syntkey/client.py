"""One connection, one command in flight; never retry uncertain HID actions."""

import asyncio
from contextlib import asynccontextmanager

from bleak import BleakClient, BleakScanner

from .protocol import COMMAND_UUID, RESPONSE_UUID, SERVICE_UUID, KEYS, Op, Result, Response, encode, text_chunks


class BridgeError(Exception):
    def __init__(self, message: str, *, completed: int = 0, uncertain: bool = False):
        super().__init__(message)
        self.completed = completed
        self.uncertain = uncertain


class DeviceError(BridgeError):
    def __init__(self, response: Response):
        self.response = response
        messages = {
            Result.NOT_ARMED: "Enable control in this session before sending input.",
            Result.USB_UNAVAILABLE: "The operator must check USB and unlock the host.",
            Result.OUTPUT_FAILED: "USB transfer was not confirmed. The operator must inspect the screen.",
            Result.STALE_ID: "Repeated command ID; inspect the screen before starting a new session.",
        }
        super().__init__(messages.get(response.result, f"Firmware rejected the command: {response.result.name}"),
                         completed=response.completed,
                         uncertain=response.result in (Result.OUTPUT_FAILED, Result.STALE_ID))


class Session:
    def __init__(self, transport, timeout: float = 5.0):
        self.transport = transport
        self.timeout = timeout
        self._lock = asyncio.Lock()
        self._next_id = 1
        self._pending: tuple[Op, int, asyncio.Future] | None = None
        self._unusable = False

    def on_disconnect(self, _client=None):
        self._unusable = True
        if self._pending and not self._pending[2].done():
            self._pending[2].set_exception(BridgeError(
                "BLE disconnected. Inspect the screen; the command will not be retried.", uncertain=True))

    def on_notification(self, _sender, data: bytearray):
        if not self._pending or self._pending[2].done():
            return
        op, request_id, future = self._pending
        try:
            response = Response.decode(bytes(data))
            if response.request_id != request_id:
                return  # A late response cannot complete a different command.
            if response.op != op:
                raise ValueError("The response belongs to a different operation.")
        except ValueError as exc:
            future.set_exception(BridgeError(str(exc), uncertain=True))
        else:
            future.set_result(response)

    async def _exchange(self, op: Op, payload: bytes = b"") -> Response:
        if self._unusable or not self.transport.is_connected:
            raise BridgeError("Session closed or previous outcome uncertain. Reconnect.")
        request_id = self._next_id
        frame = encode(op, request_id, payload)
        self._next_id += 1
        future = asyncio.get_running_loop().create_future()
        self._pending = (op, request_id, future)
        try:
            # Bound both GATT write and notification wait, not only the latter.
            async with asyncio.timeout(self.timeout):
                await self.transport.write_gatt_char(COMMAND_UUID, frame, response=True)
                response = await future
            expected = len(payload) if op == Op.TEXT else int(op in (Op.KEY, Op.CHORD))
            if response.completed > expected or (response.result == Result.OK and response.completed != expected):
                raise BridgeError("Invalid completion count in response.", uncertain=True)
            if response.result != Result.OK:
                raise DeviceError(response)
            return response
        except DeviceError:
            raise
        except asyncio.CancelledError:
            self._unusable = True
            raise
        except Exception as exc:
            self._unusable = True
            if isinstance(exc, BridgeError):
                raise
            raise BridgeError("No reliable BLE response. Inspect the screen before starting another task.",
                              uncertain=True) from exc
        finally:
            self._pending = None
            if not future.done():
                future.cancel()
            elif not future.cancelled():
                future.exception()  # Consume a disconnect racing a failed GATT write.

    async def status(self) -> Response:
        async with self._lock:
            return await self._exchange(Op.STATUS)

    async def type_text(self, text: str) -> int:
        chunks = text_chunks(text)  # Validate the WHOLE text before sending any bytes.
        completed = 0
        async with self._lock:
            for chunk in chunks:
                try:
                    response = await self._exchange(Op.TEXT, chunk)
                except BridgeError as exc:
                    exc.completed += completed
                    raise
                completed += response.completed
        return completed

    async def key(self, name: str) -> Response:
        try:
            payload = bytes([KEYS[name.upper()]])
        except KeyError:
            raise ValueError(f"Unsupported key: {name}") from None
        async with self._lock:
            return await self._exchange(Op.KEY, payload)

    async def release(self) -> Response:
        async with self._lock:
            return await self._exchange(Op.RELEASE)

    async def set_control(self, enabled: bool) -> Response:
        async with self._lock:
            return await self._exchange(Op.CONTROL, bytes([int(enabled)]))

    async def shortcut(self, modifiers: int, usage: int) -> Response:
        async with self._lock:
            return await self._exchange(Op.CHORD, bytes([modifiers, usage]))


async def scan(timeout: float = 5.0) -> list[dict]:
    discovered = await BleakScanner.discover(timeout=timeout, return_adv=True,
                                           service_uuids=[SERVICE_UUID])
    return [{"name": adv.local_name or device.name, "address": device.address}
            for device, adv in discovered.values()
            if SERVICE_UUID in [uuid.lower() for uuid in adv.service_uuids]]


@asynccontextmanager
async def connect(address: str):
    device = await BleakScanner.find_device_by_address(address, timeout=10.0)
    if device is None:
        raise BridgeError("SyntKey not found. Check power and Bluetooth; run scan.")
    session = None
    client = BleakClient(device, pair=True, timeout=60.0,
                         disconnected_callback=lambda client: session and session.on_disconnect(client))
    async with client:
        session = Session(client)
        if client.services.get_service(SERVICE_UUID) is None:
            raise BridgeError("The selected device does not provide the SyntKey service.")
        await client.start_notify(RESPONSE_UUID, session.on_notification)
        await session.status()  # Protocol compatibility handshake, without HID output.
        yield session
