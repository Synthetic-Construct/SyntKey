import argparse
import asyncio
import json
import sys

from bleak.exc import BleakError

from .client import BridgeError, connect, scan
from .protocol import KEYS, text_chunks
from .workflow import DEFAULT_HOST, hello


async def ask(_step: str, instruction: str) -> bool:
    # Keep stdout machine-readable; only explicit yes counts as confirmation.
    print(instruction + " [yes/no]", file=sys.stderr, flush=True)
    try:
        answer = await asyncio.to_thread(input)
    except EOFError:
        return False
    return answer.strip().lower() in ("yes", "y")


async def run(args) -> dict:
    if args.command == "scan":
        return {"devices": await scan()}
    if args.command == "type":
        text_chunks(args.text)
    async with connect(args.address) as session:
        if args.command == "status":
            state = await session.status()
            return {"ble_connected": True, "usb_ready": state.usb_ready, "armed": state.armed,
                    "host_model": None, "host_model_source": "unknown", "screen_verified": False}
        if args.command == "hello":
            return await hello(session, ask, args.host_name)
        if args.command in ("type", "key"):
            if not args.enable_control:
                raise ValueError("Prepare the host and pass --enable-control to explicitly allow input in this session.")
            state = await session.set_control(True)
            if not state.armed or not state.usb_ready:
                raise BridgeError("The board did not confirm enabled control. Check USB and reconnect.")
        if args.command == "type":
            completed = await session.type_text(args.text)
        elif args.command == "key":
            completed = (await session.key(args.key)).completed
        else:
            await session.release()
            return {"status": "released"}
        return {"status": "sent_unverified", "completed": completed, "screen_verified": False}


def main():
    parser = argparse.ArgumentParser(description="SyntKey: BLE bridge to USB keyboard (ESP-IDF)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scan", help="Find nearby SyntKey devices over BLE")
    for name in ("status", "hello", "type", "key", "release"):
        command = commands.add_parser(name)
        command.add_argument("--address", required=True, help="Device address returned by scan")
        if name == "hello":
            command.add_argument("--host-name", default=DEFAULT_HOST, help="Host name for the operator to confirm")
        if name in ("type", "key"):
            command.add_argument("--enable-control", action="store_true", help="Enable control in this session after preparing the host; no BOOT press")
        if name == "type":
            command.add_argument("text")
        if name == "key":
            command.add_argument("key", choices=KEYS)
    args = parser.parse_args()
    exit_code = 0
    try:
        result = asyncio.run(run(args))
        if result.get("status") in ("operator_required", "cancelled", "sent_unverified") and args.command == "hello":
            exit_code = 2
    except BridgeError as exc:
        result = {"status": "operator_required", "instruction": str(exc), "completed": exc.completed,
                  "outcome_uncertain": exc.uncertain, "screen_verified": False}
        exit_code = 2
    except (BleakError, OSError, ValueError, TimeoutError) as exc:
        result = {"status": "error", "message": str(exc) or "The operation timed out.", "screen_verified": False}
        exit_code = 1
    except KeyboardInterrupt:
        result = {"status": "interrupted", "instruction": "Inspect the screen before sending text again.",
                  "screen_verified": False}
        exit_code = 130
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(exit_code)
