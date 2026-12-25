"""Operator-assisted first acceptance test; no screen access is implied."""

from .client import BridgeError

HELLO = "Hello Traveler"
DEFAULT_HOST = "My computer"


async def hello(session, ask, host_name: str = DEFAULT_HOST) -> dict:
    if not host_name.strip():
        raise ValueError("Enter a host name.")
    result = {"task": "hello", "text": HELLO, "host": {"name": host_name, "source": "configuration"},
              "status": "cancelled", "completed": 0, "screen_verified": False}
    if not await ask("prepare_host", f"Confirm that the host is {host_name}. Unlock it, focus an empty text field, "
                     "select English (US) for the physical keyboard and turn Caps Lock off. Ready?"):
        return result
    result["host"]["source"] = "operator"
    state = await session.status()
    if not state.usb_ready:
        result.update(status="operator_required", instruction="Check the USB cable/adapter and whether the host recognizes the keyboard.")
        return result
    try:
        if not state.armed:
            if not await ask("enable_control", "Enable control for 120 seconds and send Hello Traveler to the prepared host?"):
                return result
            state = await session.set_control(True)
            if not state.armed or not state.usb_ready:
                result.update(status="operator_required", instruction="The board did not confirm enabled control. Check USB and reconnect.")
                return result
        result["completed"] = await session.type_text(HELLO)
    except BridgeError as exc:
        result.update(status="operator_required", completed=exc.completed, outcome_uncertain=exc.uncertain,
                      instruction=str(exc))
        return result
    result["status"] = "sent_unverified"
    if await ask("verify", f"Does the field on the host screen ({host_name}) show exactly {HELLO}?"):
        result.update(status="verified_by_operator", screen_verified=True, verification_source="operator")
    return result
