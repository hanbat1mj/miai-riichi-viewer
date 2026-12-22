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
"""Transactional queue handoff, including delayed work."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from enum import IntFlag
import sqlite3
import time
from typing import AsyncIterator

from miai.server.broker.client import BrokerUnavailable, InvalidPublication, Publisher
from miai.server.broker.limits import QueueFull
from miai.server.broker.messages import Message, MessagePriority
from miai.server.broker.schemas import Schemas
from miai.server.database import Database
from miai.server.faults import place_of
from miai.server.thread_work import run_threaded


class PublicationReport(IntFlag):
    """A rejected attempt can follow a different attempt with an unknown outcome."""

    INVALID = 1
    UNCONFIRMED = 2


class Outbox:
    """Only unconfirmed effects live here. The domain keeps the receipt after deletion.

    The increasing row number fences a late confirm even when the same logical job is
    admitted again. The message identity, trace, kind, body and priority survive a retry.
    Each game uses one database. Only the producing service drains its rows.
    """

    def __init__(self, db: Database) -> None:
        self.db = db
        self.wake = asyncio.Event()
        with db.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT, producer TEXT NOT NULL,
                queue TEXT NOT NULL, kind TEXT NOT NULL, message_id TEXT NOT NULL,
                request_id TEXT NOT NULL, body BLOB NOT NULL, priority INTEGER NOT NULL,
                due_at REAL NOT NULL, reported INTEGER NOT NULL, UNIQUE(producer, queue, kind, message_id))""")
            conn.execute("CREATE INDEX IF NOT EXISTS outbox_due ON outbox(producer, due_at)")
            conn.execute("""CREATE INDEX IF NOT EXISTS outbox_priority
                ON outbox(producer, queue, reported, priority DESC, due_at, id)""")

    @staticmethod
    def stage_in(conn: sqlite3.Connection, producer: str, queue: str, message: Message, *,
                 priority: MessagePriority, due_at: float) -> int:
        identity = (producer, queue, message.kind, message.message_id)
        inserted = conn.execute("""INSERT INTO outbox
            (producer, queue, kind, message_id, request_id, body, priority, due_at, reported)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0) ON CONFLICT(producer, queue, kind, message_id) DO NOTHING""",
            (*identity, message.request_id, message.body.model_dump_json().encode(), priority.value, due_at))
        if inserted.rowcount:
            return inserted.lastrowid
        return conn.execute("""SELECT id FROM outbox
            WHERE producer = ? AND queue = ? AND kind = ? AND message_id = ?""", identity).fetchone()[0]

    @staticmethod
    def replace_in(conn: sqlite3.Connection, producer: str, queue: str, message: Message, *,
                   priority: MessagePriority, due_at: float) -> int:
        """Reissue consumed work in a new row, independently of any delayed confirmation."""
        conn.execute("""DELETE FROM outbox WHERE producer = ? AND queue = ? AND kind = ? AND message_id = ?""",
                     (producer, queue, message.kind, message.message_id))
        return Outbox.stage_in(conn, producer, queue, message, priority = priority, due_at = due_at)

    def stage(self, producer: str, queue: str, message: Message, *, priority: MessagePriority, due_at: float) -> int:
        with self.db.write_transaction() as conn:
            return self.stage_in(conn, producer, queue, message, priority = priority, due_at = due_at)

    def load(self, id: int) -> sqlite3.Row | None:
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM outbox WHERE id = ?", (id,)).fetchone()

    def confirmed_in(self, conn: sqlite3.Connection, row: sqlite3.Row) -> None:
        conn.execute("DELETE FROM outbox WHERE id = ?", (row['id'],))

    def confirm(self, row: sqlite3.Row) -> None:
        with self.db.write_transaction() as conn:
            self.confirmed_in(conn, row)

    @staticmethod
    def message(row: sqlite3.Row, schemas: Schemas) -> Message:
        body = schemas.definition(row["kind"]).model.model_validate_json(row["body"])
        return Message(row["message_id"], row["request_id"], time.time(), row["kind"], body, schemas = schemas)

    def set_report(self, id: int, report: PublicationReport) -> bool:
        """The dispatch lock protects one attempt. A confirmed or replaced row is already gone."""
        with self.db.write_transaction() as conn:
            return conn.execute("UPDATE outbox SET reported = ? WHERE id = ?", (report, id)).rowcount == 1

    def report(self, client: Publisher, row: sqlite3.Row, error: Exception) -> None:
        """The dispatch lock spans reporting and marking across all producer generations."""
        evidence = dict(outbox = row['id'], row_repr = repr(dict(row)), error = str(error))
        client.events.faults.record('broker_message_invalid',
            f"Outbox {row['id']} from {row['producer']} to {row['queue']} remains pending ({type(error).__name__})",
            evidence = evidence, place = place_of(error))
        self.set_report(row["id"], row["reported"] | PublicationReport.INVALID)

    def publication(self, row: sqlite3.Row, schemas: Schemas) -> tuple[Message, MessagePriority]:
        try:
            return self.message(row, schemas), MessagePriority(row['priority'])
        except (ValueError, KeyError, TypeError) as error:
            raise InvalidPublication(str(error)) from error

    async def dispatch(self, client: Publisher, id: int) -> bool:
        """Attempt the committed effect once. An ambiguous or refused publish stays pending."""
        async with self.db.exclusive(f"outbox:{id}"):
            row = await run_threaded(self.load, id)
            if row is None:
                return True
            if row["due_at"] > time.time():
                self.wake.set()
                return False
            try:
                message, priority = self.publication(row, client.schemas)
                await client.publish_pending(self, row, message, priority = priority)
            except (BrokerUnavailable, QueueFull):
                return False
            except InvalidPublication as error:
                if not row['reported'] & PublicationReport.INVALID:
                    await run_threaded(self.report, client, row, error)
                return False
            return True

    def ready(self, producer: str, now: float) -> tuple[list[str], float | None]:
        with self.db.connection() as conn:
            queues = conn.execute("SELECT DISTINCT queue FROM outbox WHERE producer = ? AND due_at <= ?",
                                  (producer, now)).fetchall()
            due = conn.execute("SELECT MIN(due_at) FROM outbox WHERE producer = ? AND due_at > ?",
                               (producer, now)).fetchone()[0]
        return [row[0] for row in queues], due

    def first(self, producer: str, queue: str) -> int | None:
        # Ordinary producers record only INVALID. Keep this ordering on outbox_priority.
        with self.db.connection() as conn:
            row = conn.execute("""SELECT id FROM outbox WHERE producer = ? AND queue = ? AND due_at <= ?
                ORDER BY reported, priority DESC, due_at, id LIMIT 1""",
                (producer, queue, time.time())).fetchone()
        return None if row is None else row[0]

    def reported(self, producer: str, queue: str) -> list[int]:
        with self.db.connection() as conn:
            rows = conn.execute("""SELECT id FROM outbox WHERE producer = ? AND queue = ?
                AND (reported & ?) != 0 AND due_at <= ? ORDER BY priority DESC, due_at, id""",
                (producer, queue, PublicationReport.INVALID, time.time()))
            return [row[0] for row in rows]

    async def drain(self, client: Publisher, producer: str, queue: str) -> None:
        # A bad row moves behind fresh work. Revisit each retained fault at most once
        # per pass so even a second repaired row can progress behind a broken first one.
        failed = set()
        while (id := await run_threaded(self.first, producer, queue)) is not None:
            if id in failed:
                for other in await run_threaded(self.reported, producer, queue):
                    if other not in failed:
                        await self.dispatch(client, other)
                return
            if not await self.dispatch(client, id):
                row = await run_threaded(self.load, id)
                if row is None or not row['reported'] & PublicationReport.INVALID:
                    return
                failed.add(id)

    async def run(self, client: Publisher, producer: str) -> None:
        """Recover on start and missed wakes, with one independent channel of work per queue."""
        sending: dict[str, asyncio.Task] = {}
        async with asyncio.TaskGroup() as tasks:
            while True:
                self.wake.clear()
                queues, due = await run_threaded(self.ready, producer, time.time())
                for queue in queues:
                    if queue not in sending or sending[queue].done():
                        sending[queue] = tasks.create_task(self.drain(client, producer, queue))
                # A replacement process can share the WAL, but never this process's event.
                delay = .5 if due is None else max(0., min(.5, due - time.time()))
                try:
                    await asyncio.wait_for(self.wake.wait(), delay)
                except TimeoutError:
                    pass

    @asynccontextmanager
    async def serving(self, client: Publisher, producer: str) -> AsyncIterator[None]:
        async with asyncio.TaskGroup() as tasks:
            sender = tasks.create_task(self.run(client, producer))
            try:
                yield
            finally:
                sender.cancel()
