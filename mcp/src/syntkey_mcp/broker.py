"""Single-device relay. Dispatch once; never replay an uncertain HID action."""

import asyncio
import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path


class RelayError(Exception):
    pass


class Broker:
    def __init__(self, ledger: Path, *, timeout: float = 60, poll_timeout: float = 15):
        self.timeout = timeout
        self.poll_timeout = poll_timeout
        self.db = sqlite3.connect(ledger)
        self.db.execute("CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL, result TEXT)")
        for op_id, state in self.db.execute("SELECT id, state FROM operations WHERE result IS NULL").fetchall():
            self._save(op_id, self._failure("Relay restarted. Inspect the host before another action.", state == "dispatched"))
        self.session = None
        self.expires = 0.0
        self.seen = 0.0
        self.status = {}
        self.pending = None
        self.ready = asyncio.Event()
        self.waiters = {}
        self.polling = False

    @staticmethod
    def _failure(message: str, uncertain: bool = False) -> dict:
        return {"status": "operator_required", "message": message,
                "outcome_uncertain": uncertain, "screen_verified": False}

    def _save(self, op_id: str, result: dict):
        self.db.execute("UPDATE operations SET state='finished', result=? WHERE id=?", (json.dumps(result), op_id))
        self.db.commit()
        waiter = self.waiters.get(op_id) if hasattr(self, "waiters") else None
        if waiter and not waiter.done():
            waiter.set_result(result)

    def _end_pending(self, message: str, operation_id: str | None = None):
        if operation_id is not None and (not self.pending or self.pending["id"] != operation_id):
            return
        if self.pending:
            op = self.pending
            row = self.db.execute("SELECT state FROM operations WHERE id=?", (op["id"],)).fetchone()
            self._save(op["id"], self._failure(message, row[0] == "dispatched"))
            self.pending = None
        self.ready.set()

    def register(self, status: dict) -> dict:
        now = time.time()
        if self.session and now < self.expires and now - self.seen < 90:
            raise RelayError("Another bridge session is active. Stop it first.")
        self._end_pending("The previous bridge session ended. Inspect the host.")
        self.session = str(uuid.uuid4())
        self.expires = now + 1800
        self.seen = now
        self.status = status
        self.ready.clear()
        return {"session": self.session, "expires_at": self.expires}

    def _check(self, session: str):
        if session != self.session or time.time() >= self.expires:
            raise RelayError("Bridge session expired or was stopped. Start it manually in SyntKey.")

    def stop(self, session: str):
        self._check(session)
        self._end_pending("The operator stopped the bridge. Inspect any unfinished action.")
        self.session = None
        self.status = {}

    def device_status(self) -> dict:
        online = bool(self.session and time.time() < self.expires and time.time() - self.seen < 90)
        return {"bridge_online": online, "last_seen_seconds_ago": round(time.time() - self.seen, 1) if self.seen else None,
                "authorization_expires_at": self.expires if online else None,
                "device": self.status if online else {}, "operation_in_progress": self.pending is not None,
                "screen_access": False, "screen_verified": False}

    async def poll(self, session: str, status: dict) -> dict:
        self._check(session)
        if self.polling:
            raise RelayError("Only one poll may be active.")
        self.polling = True
        try:
            self.seen = time.time()
            self.status = status
            if not self.pending:
                self.ready.clear()
                try:
                    await asyncio.wait_for(self.ready.wait(), self.poll_timeout)
                except TimeoutError:
                    pass
            self._check(session)
            self.seen = time.time()
            if not self.pending:
                return {"command": None}
            op = self.pending
            row = self.db.execute("SELECT state FROM operations WHERE id=?", (op["id"],)).fetchone()
            if row[0] != "queued":
                return {"command": None}
            remaining = op["deadline"] - time.time()
            if remaining <= 0:
                self._end_pending("The command expired before delivery. Nothing was sent.")
                return {"command": None}
            self.db.execute("UPDATE operations SET state='dispatched' WHERE id=?", (op["id"],))
            self.db.commit()
            return {"command": {"id": op["id"], "action": op["action"], "arguments": op["arguments"],
                                "valid_for_ms": int(remaining * 1000), "deadline_at": op["deadline"]}}
        finally:
            self.polling = False

    def result(self, session: str, op_id: str, result: dict):
        self._check(session)
        self.seen = time.time()
        row = self.db.execute("SELECT state, result FROM operations WHERE id=?", (op_id,)).fetchone()
        if not row:
            raise RelayError("Unknown operation.")
        if row[1] is not None:
            return  # A repeated result never causes another HID action.
        if not self.pending or self.pending["id"] != op_id or row[0] != "dispatched":
            raise RelayError("Operation was not dispatched to this session.")
        # A device transport acknowledgement is never a screen observation.
        result = {**result, "screen_verified": False, "operation_id": op_id}
        self._save(op_id, result)
        self.pending = None

    async def execute(self, operation_id: str, action: str, arguments: dict) -> dict:
        try:
            operation_id = str(uuid.UUID(operation_id))
        except (ValueError, AttributeError):
            return self._failure("operation_id must be a UUID. Reuse it to inspect the same attempt, never to replay it.")
        digest = hashlib.sha256(json.dumps([action, arguments], sort_keys=True).encode()).hexdigest()
        previous = self.db.execute("SELECT digest, result FROM operations WHERE id=?", (operation_id,)).fetchone()
        if previous:
            if previous[0] != digest:
                return self._failure("This operation_id belongs to different arguments.")
            if previous[1] is not None:
                return json.loads(previous[1])
            return {"status": "in_progress", "operation_id": operation_id, "screen_verified": False}
        if not self.device_status()["bridge_online"]:
            return self._failure("Open SyntKey, connect the board, and start the Grok bridge on the Master device.")
        if self.pending:
            return self._failure("Another operation is in progress. Do not send overlapping actions.")
        if self.db.execute("SELECT COUNT(*) FROM operations").fetchone()[0] >= 10000:
            return self._failure("Operation ledger is full. Ask the operator to archive it while the bridge is stopped.")
        self.db.execute("INSERT INTO operations VALUES (?, ?, 'queued', NULL)", (operation_id, digest))
        self.db.commit()
        future = asyncio.get_running_loop().create_future()
        self.waiters[operation_id] = future
        self.pending = {"id": operation_id, "action": action, "arguments": arguments, "deadline": time.time() + self.timeout}
        self.ready.set()
        try:
            return await asyncio.wait_for(asyncio.shield(future), self.timeout)
        except TimeoutError:
            self._end_pending("No confirmed result before the deadline. Inspect the host; do not repeat the action.", operation_id)
            return json.loads(self.db.execute("SELECT result FROM operations WHERE id=?", (operation_id,)).fetchone()[0])
        except asyncio.CancelledError:
            self._end_pending("The caller cancelled. Inspect the host before sending anything else.", operation_id)
            raise
        finally:
            self.waiters.pop(operation_id, None)

    def close(self):
        self._end_pending("Relay shut down. Inspect the host before another action.")
        self.db.close()
