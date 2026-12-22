# SPDX-License-Identifier: CPAL-1.0
#
# The contents of this file are subject to the Common Public Attribution License Version
# 1.0 (the “License”); you may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://opensource.org/license/CPAL-1.0. The
# License is based on the Mozilla Public License Version 1.1 but Sections 14 and 15 have
# been added to cover use of software over a computer network and provide for limited
# attribution for the Original Developer. In addition, Exhibit A has been modified to be
# consistent with Exhibit B.
# Software distributed under the License is distributed on an “AS IS” basis, WITHOUT
# WARRANTY OF ANY KIND, either express or implied. See the License for the specific
# language governing rights and limitations under the License.
# The Original Code is Miai Riichi Viewer.
# The Initial Developer of the Original Code is nanomena.
# All portions of the code written by nanomena are Copyright (c) 2026 nanomena. All Rights
# Reserved.
"""Resumable table decisions. No delivery, coroutine or process owns a suspended turn."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import time
from typing import TYPE_CHECKING, AsyncIterator, Awaitable, Callable, Iterator

from miai.server.broker.client import Publisher, Transport
from miai.server.broker.commands import Commands
from miai.server.broker.messages import Message, MessagePriority
from miai.server.broker.schemas import Body
from miai.server.broker.worker import CallbackHandler, WakeupHandler, Worker
from miai.server.database import Database
from miai.server.seats.identity import seat_request_id
from miai.server.seats.messages import Resume
from miai.server.telemetry import DecisionTimes
from miai.server.thread_work import finish_on_cancel

if TYPE_CHECKING:
    from miai.server.broker.runtime import Runtime


# A failed model execution and a stalled table resume on the same repair schedule.
STALL_RETRY_SECONDS = 30.0


def decision_priority(body: Body) -> MessagePriority:
    if isinstance(body, Resume) and body.lane == "mimic":
        return MessagePriority.NORMAL
    return MessagePriority.HIGH


@dataclass(frozen = True)
class TableTurn:
    code: str
    created: float
    lane: str
    hand: str

    def key(self, operation: dict) -> str:
        return seat_request_id(self.code, dict(created = self.created, lane = self.lane, hand = self.hand, op = operation))

    def callback(self, game: str, decision: str) -> tuple[str, str, Body]:
        return "resume:" + decision, game + ".table.resume", Resume(
            decision = decision, code = self.code, created = self.created, lane = self.lane, hand = self.hand)


@dataclass(frozen = True)
class CommandTurn:
    """A stateless suggestion continues the original request, including its decision key."""

    message: Message

    def key(self, operation: dict) -> str:
        return seat_request_id(self.message.message_id, operation)

    def callback(self, game: str, decision: str) -> tuple[str, str, Body]:
        return self.message.message_id, self.message.kind, self.message.body


turn: ContextVar[TableTurn | CommandTurn] = ContextVar('table_turn')


@contextmanager
def continuing(message: Message) -> Iterator[None]:
    marker = turn.set(CommandTurn(message))
    try:
        yield
    finally:
        turn.reset(marker)


@contextmanager
def playing(code: str, created: float, lane: str, hand: str) -> Iterator[None]:
    """Bind the journal identity to this drive and its concurrent seat tasks."""
    marker = turn.set(TableTurn(code, created, lane, hand))
    try:
        yield
    finally:
        turn.reset(marker)


class Submitted(Exception):
    """The next table input belongs to the broker."""


class Decisions:
    def __init__(self, commands: Commands, client: Publisher, queue: str, *, table_queue: str) -> None:
        self.commands, self.client, self.queue = commands, client, queue
        self.table_queue = table_queue
        self.game = queue.partition(".")[0]
        self.latency = DecisionTimes(commands.db)
        with commands.db.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS seat_turns (
                decision TEXT PRIMARY KEY, id TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
                output INTEGER NOT NULL, seat TEXT UNIQUE NOT NULL)""")

            conn.execute("""CREATE TABLE IF NOT EXISTS seat_closes (
                decision TEXT PRIMARY KEY, queue TEXT NOT NULL, kind TEXT NOT NULL,
                id TEXT NOT NULL, trace TEXT NOT NULL, body TEXT NOT NULL)""")

    @staticmethod
    def unsettled_seats_in(conn: sqlite3.Connection) -> set[str]:
        """A staged start can still allocate a seat, including a start submitted by its close."""
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'seat_turns'").fetchone() is None:
            return set()
        rows = conn.execute("""SELECT seat FROM seat_turns
                               UNION SELECT json_extract(body, '$.seat_id') FROM seat_closes""")
        return {row[0] for row in rows}

    def stage_close(self, queue: str, close: Message, pending: Message | None) -> int | None:
        """Serialize eviction with decision submission and completion, including across a takeover."""
        with self.commands.db.write_transaction() as conn:
            if self.commands.result_in(conn, close.message_id) is not None:
                return None
            if conn.execute("SELECT 1 FROM seat_closes WHERE id = ?", (close.message_id,)).fetchone():
                return None
            # A successor knows the seat even when its journal predates the last submission.
            staged = conn.execute("SELECT decision FROM seat_turns WHERE seat = ?",
                                  (close.body.seat_id,)).fetchone()
            if staged is not None:
                decision = staged["decision"]
                output = None
            elif pending is not None and self.commands.result_in(conn, pending.message_id) is None:
                # The submitting task was interrupted before committing the outbox entry.
                decision = pending.message_id
                output = self.commands.outbox.stage_in(conn, "table", queue, pending,
                    priority = MessagePriority.HIGH, due_at = pending.enqueued_at)
            else:
                return self.commands.outbox.stage_in(conn, "table", queue, close,
                    priority = MessagePriority.NORMAL, due_at = close.enqueued_at)
            conn.execute("""INSERT INTO seat_closes VALUES (?, ?, ?, ?, ?, ?)""",
                         (decision, queue, close.kind, close.message_id, close.request_id, close.body.model_dump_json()))
            return output

    async def close(self, queue: str, message: Message, *, pending: Message | None) -> None:
        output = await asyncio.to_thread(self.stage_close, queue, message, pending)
        if output is not None:
            await self.commands.outbox.dispatch(self.client, output)

    @classmethod
    def open(cls, path: Path, client: Publisher, queue: str, *, table_queue: str) -> Decisions:
        return cls(Commands(Database(path)), client, queue, table_queue = table_queue)

    def stage(self, queue: str, message: Message, target: TableTurn | CommandTurn,
              seat: str) -> tuple[dict | None, int | None]:
        decision = message.message_id
        with self.commands.db.write_transaction() as conn:
            answer = self.commands.result_in(conn, decision)
            if answer is not None:
                return answer, None
            staged = conn.execute("SELECT output FROM seat_turns WHERE decision = ?", (decision,)).fetchone()
            if staged is not None:
                return None, staged[0]
            id, kind, body = target.callback(self.game, decision)
            output = self.commands.outbox.stage_in(conn, "table", queue, message,
                                                    priority = decision_priority(body), due_at = message.enqueued_at)
            conn.execute("INSERT INTO seat_turns VALUES (?, ?, ?, ?, ?, ?)",
                         (decision, id, kind, body.model_dump_json(), output, seat))
            return None, output

    async def step(self, queue: str, message: Message, *, seat: str) -> dict:
        answer, output = await asyncio.to_thread(self.stage, queue, message, turn.get(), seat)
        if answer is not None:
            return answer
        await self.commands.outbox.dispatch(self.client, output)
        raise Submitted

    def destination_in(self, conn: sqlite3.Connection, decision: str) -> tuple[str, str, Body] | None:
        row = conn.execute("SELECT id, kind, body FROM seat_turns WHERE decision = ?", (decision,)).fetchone()
        if row is None:
            return None
        body = self.client.schemas.definition(row['kind']).model.model_validate_json(row['body'])
        return row['id'], row['kind'], body

    def finish(self, message: Message, answer: dict, seconds: float | None) -> int | None:
        """Commit exactly one decision and its follow-up before ACK, even if the broker is down."""
        decision, schemas = message.message_id, self.client.schemas
        with self.commands.db.write_transaction() as conn:
            if self.commands.result_in(conn, decision) is not None:
                return None
            close = conn.execute("DELETE FROM seat_closes WHERE decision = ? RETURNING *", (decision,)).fetchone()
            target = self.destination_in(conn, decision)
            if close is None and ("failure" in answer or answer.get("refusal") == "capacity"):
                # No decision was made. Preserve the Riichi runtime request, the seat ordering and the
                # original destination. A late confirm may only remove the earlier outbox row.
                priority = decision_priority(target[2]) if target else MessagePriority.NORMAL
                output = self.commands.outbox.replace_in(conn, "table", self.queue, message,
                    priority = priority, due_at = time.time() + STALL_RETRY_SECONDS)
                conn.execute("UPDATE seat_turns SET output = ? WHERE decision = ?", (output, decision))
                return output
            self.commands.finish_in(conn, decision, answer)
            conn.execute("DELETE FROM seat_turns WHERE decision = ?", (decision,))
            if close is not None:
                body = schemas.definition(close['kind']).model.model_validate_json(close['body'])
                follow = Message(close['id'], close['trace'], time.time(), close['kind'], body, schemas = schemas)
                queue, priority = close['queue'], MessagePriority.NORMAL
            else:
                if target is None:
                    return None
                if seconds is not None and "failure" not in answer and "refusal" not in answer:
                    self.latency.record_in(conn, seconds)
                id, kind, body = target
                follow = Message(id, message.request_id, time.time(), kind, body, schemas = schemas)
                queue, priority = self.table_queue, decision_priority(body)
            return self.commands.outbox.stage_in(conn, "seat", queue, follow, priority = priority, due_at = follow.enqueued_at)

    def handler(self, run: Callable[[Message, str], dict | Awaitable[dict]]) -> CallbackHandler:
        """A seat spans many request IDs. Fence every mutation through receipt and outbox commit."""
        return SeatCommand(run, self.commands, self.finish)


class SeatCommand(CallbackHandler):
    def operation_key(self, message: Message) -> str:
        return "seat:" + message.body.seat_id


@asynccontextmanager
async def decision_worker(runtime: Runtime, client: Transport, worker_id: str, *, game: str, pool_name: str,
                          table_queue: str, handlers: Callable[[Decisions], dict], warm_up: Callable[[], None],
                          identity: str, state: dict) -> AsyncIterator[Worker]:
    """A seat owns its decision store until the last delivery has released the model."""
    owner = runtime.games[game]
    queue, = runtime.topology.pools[pool_name].queues
    decisions = Decisions.open(Path(owner.settings["database"]), client, queue, table_queue = table_queue)
    with closing(decisions.commands.db):
        worker = Worker(client, pool_name, worker_id, jobs = None, faults = owner.faults,
                        handlers = {queue: handlers(decisions)}, schemas = runtime.schemas,
                        warm_up = warm_up, identity = identity, state = state)
        try:
            yield worker
        finally:
            if worker.consumers.tasks:
                await finish_on_cancel(asyncio.gather(*worker.consumers.tasks, return_exceptions = True))


def resume_handler(service) -> WakeupHandler:
    """A notice may be repeated. Only the current journal and its decision can advance play."""
    async def resume(message: Message, id: str) -> dict:
        body = message.body
        row = await asyncio.to_thread(service.store.get, body.code)
        if row is None or row.created_at != body.created:
            return dict(resumed = False)
        await service.resume(body)
        return dict(resumed = True)

    def renew(message: Message, exhausted: bool) -> int | None:
        due = service.store.clock() + (0. if exhausted else STALL_RETRY_SECONDS)
        return service.store.renew_notice(message, priority = decision_priority(message.body), due_at = due)

    return WakeupHandler(resume, service.store.commands, renew)
