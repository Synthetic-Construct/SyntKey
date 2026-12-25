import asyncio
import uuid

import pytest

from syntkey_mcp.broker import Broker, RelayError


@pytest.fixture
def broker(tmp_path):
    value = Broker(tmp_path / "ledger.sqlite", timeout=0.1, poll_timeout=0.01)
    yield value
    value.close()


async def test_delivery_is_once_and_same_id_returns_cached_result(broker):
    session = broker.register({"host": "Test host"})["session"]
    op_id = str(uuid.uuid4())
    task = asyncio.create_task(broker.execute(op_id, "text", {"text": "Hi"}))
    await asyncio.sleep(0)
    command = (await broker.poll(session, {}))["command"]
    assert command["id"] == op_id
    assert (await broker.poll(session, {}))["command"] is None
    broker.result(session, op_id, {"status": "sent_unverified", "completed": 2, "screen_verified": True})
    result = await task
    assert result["screen_verified"] is False
    assert await broker.execute(op_id, "text", {"text": "Hi"}) == result
    assert (await broker.poll(session, {}))["command"] is None
    assert (await broker.execute(op_id, "text", {"text": "Other"}))["status"] == "operator_required"


async def test_deadline_after_delivery_is_uncertain_and_never_requeued(broker):
    session = broker.register({})["session"]
    op_id = str(uuid.uuid4())
    task = asyncio.create_task(broker.execute(op_id, "open_terminal", {}))
    await asyncio.sleep(0)
    await broker.poll(session, {})
    result = await task
    assert result["outcome_uncertain"] is True
    assert (await broker.poll(session, {}))["command"] is None
    assert await broker.execute(op_id, "open_terminal", {}) == result


async def test_undelivered_expired_command_cannot_run_later(broker):
    session = broker.register({})["session"]
    result = await broker.execute(str(uuid.uuid4()), "open_terminal", {})
    assert result["outcome_uncertain"] is False
    assert (await broker.poll(session, {}))["command"] is None


async def test_stopped_session_cannot_dispatch_or_accept_results(broker):
    session = broker.register({})["session"]
    op_id = str(uuid.uuid4())
    task = asyncio.create_task(broker.execute(op_id, "text", {"text": "Hi"}))
    await asyncio.sleep(0)
    broker.stop(session)
    assert (await task)["outcome_uncertain"] is False
    with pytest.raises(RelayError):
        await broker.poll(session, {})
    with pytest.raises(RelayError):
        broker.result(session, op_id, {"status": "sent_unverified"})


async def test_restart_preserves_uncertain_outcome(tmp_path):
    path = tmp_path / "ledger.sqlite"
    old = Broker(path)
    session = old.register({})["session"]
    op_id = str(uuid.uuid4())
    task = asyncio.create_task(old.execute(op_id, "open_terminal", {}))
    await asyncio.sleep(0)
    await old.poll(session, {})
    # Simulate crash recovery while an operation is recorded as dispatched.
    new = Broker(path)
    new.register({})
    result = await new.execute(op_id, "open_terminal", {})
    assert result["outcome_uncertain"] is True
    assert new.pending is None
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    old.close()
    new.close()


async def test_concurrent_commands_and_second_bridge_are_rejected(broker):
    session = broker.register({})["session"]
    with pytest.raises(RelayError):
        broker.register({})
    task = asyncio.create_task(broker.execute(str(uuid.uuid4()), "open_terminal", {}))
    await asyncio.sleep(0)
    assert (await broker.execute(str(uuid.uuid4()), "text", {"text": "Hi"}))["status"] == "operator_required"
    broker.stop(session)
    await task
