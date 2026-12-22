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
"""Offline delivery in one process. Only wake-ups live in memory."""

from __future__ import annotations

import asyncio
from functools import cached_property
import json
import sqlite3
from typing import Awaitable, Callable

from miai.server.broker.client import Incoming, Subscription, publication_fields
from miai.server.broker.events import JobEvents
from miai.server.broker.messages import Envelope, JobMessage, Message, MessagePriority
from miai.server.broker.schemas import PROBE, Schemas
from miai.server.broker.outbox import Outbox
from miai.server.broker.timestamps import enqueue_seconds, timestamp_microseconds
from miai.server.broker.topology import Topology
from miai.server.database import Database
from miai.server.thread_work import run_threaded


# SQLite rows retain their original metadata and body format across desktop updates.
STORED_SCHEMA = 1


class LocalDelivery:
    def __init__(self, db: Database, row: sqlite3.Row):
        self.db, self.row = db, row
        self.message_id, self.body = row['message_id'], row['body']
        self.attempt = row['deliveries'] - 1
        self.settled = False

    @cached_property
    def metadata(self) -> dict:
        fields = json.loads(self.row['headers'])
        if type(fields) is not dict or type(fields['schema']) is not int or fields['schema'] != STORED_SCHEMA:
            raise ValueError('Unknown local delivery schema.')
        return fields

    @cached_property
    def priority(self) -> MessagePriority:
        return MessagePriority(self.row['priority'])

    @property
    def job_step(self) -> int:
        return self.metadata['job_step']

    def envelope(self, *, schemas: Schemas) -> Envelope:
        # Check priority before any handler can apply a malformed delivery.
        _ = self.priority
        fields = self.metadata
        return Envelope(self.message_id, fields['request_id'], enqueue_seconds(fields), fields['kind'], schemas = schemas)

    def remove(self) -> None:
        with self.db.write_transaction() as conn:
            conn.execute('DELETE FROM local_deliveries WHERE id = ?', (self.row['id'],))

    async def ack(self) -> None:
        await asyncio.to_thread(self.remove)
        self.settled = True

    async def reject(self) -> None:
        await self.ack()

    async def requeue(self) -> None:
        # The row is already pending and keeps its position among equal priorities.
        self.settled = True


class LocalClient:
    """One reader per local delivery source. A row survives every exit before acknowledgement.

    The process owns the data directory exclusively. Readers take one message
    at a time so that losing the process cannot strand a prefetch reservation.
    """

    def __init__(self, db: Database, topology: Topology, *, events: JobEvents, schemas: Schemas):
        self.db, self.topology, self.events, self.schemas = db, topology, events, schemas
        self.wake = {name: asyncio.Event() for name in topology.queues}
        self.readers: set[str] = set()
        with db.write_transaction() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS local_deliveries (
                id INTEGER PRIMARY KEY,
                queue TEXT NOT NULL,
                message_id TEXT NOT NULL,
                headers TEXT NOT NULL,
                body BLOB NOT NULL,
                priority INTEGER NOT NULL,
                deliveries INTEGER NOT NULL DEFAULT 0
            )''')
            conn.execute('''CREATE INDEX IF NOT EXISTS local_delivery_order
                            ON local_deliveries(queue, priority DESC, id)''')

    def enqueue(self, outbox: Outbox, row: sqlite3.Row, message: Message, priority: MessagePriority) -> None:
        """A crash leaves the original work or the delivery, never both for this step."""
        metadata = dict(request_id = message.request_id, enqueued_at_us = timestamp_microseconds(message.enqueued_at),
                        kind = message.kind, schema = STORED_SCHEMA)
        if isinstance(message, JobMessage):
            metadata['job_step'] = message.job_step
        body = json.dumps(message.body.model_dump(), ensure_ascii = False, allow_nan = False, separators = (',', ':')).encode()
        with outbox.db.write_transaction() as conn:
            conn.execute('''INSERT INTO local_deliveries (queue, message_id, headers, body, priority)
                            VALUES (?, ?, ?, ?, ?)''',
                         (row["queue"], message.message_id, json.dumps(metadata), body, priority.value))
            outbox.confirmed_in(conn, row)

    async def publish_pending(self, outbox: Outbox, row: sqlite3.Row, message: Message, *,
                              priority: MessagePriority) -> None:
        queue = row["queue"]
        fields = publication_fields(self, queue, message)
        try:
            await run_threaded(self.enqueue, outbox, row, message, priority)
        finally:
            # A closing window can cancel the caller after the commit. The reader still needs its wake.
            self.notify(queue)
        if message.kind != PROBE:
            self.events.record(event = 'queued', job_id = message.message_id, **fields)

    def notify(self, queue: str) -> None:
        self.wake[queue].set()

    def next_id(self, conn: sqlite3.Connection, queue: str) -> sqlite3.Row | None:
        return conn.execute('''SELECT id FROM local_deliveries WHERE queue = ?
                               ORDER BY priority DESC, id LIMIT 1''', (queue,)).fetchone()

    def take(self, queue: str) -> LocalDelivery | None:
        with self.db.write_transaction() as conn:
            selected = self.next_id(conn, queue)
            if selected is None:
                return None
            row = conn.execute('''UPDATE local_deliveries SET deliveries = deliveries + 1
                                  WHERE id = ? RETURNING *''', (selected['id'],)).fetchone()
        return LocalDelivery(self.db, row)

    async def subscribe(self, queue: str, handler: Callable[[Incoming], Awaitable[None]], *, prefetch: int, tag: str,
                        failure: asyncio.Future[Exception]) -> Subscription:
        wake = self.wake[queue]
        if queue in self.readers:
            raise RuntimeError(f"Local queue {queue} already has a reader.")
        self.readers.add(queue)
        stopping = False

        async def consume() -> None:
            try:
                while not stopping:
                    wake.clear()
                    incoming = await asyncio.to_thread(self.take, queue)
                    if incoming is None:
                        await wake.wait()
                    else:
                        await handler(incoming)
                        if not incoming.settled:
                            raise RuntimeError(f"Unsettled delivery on {queue}.")
            except Exception as error:
                if not failure.done():
                    failure.set_result(error)
            finally:
                self.readers.remove(queue)

        reader = asyncio.create_task(consume(), name = f'{tag}:{queue}')

        async def cancel() -> None:
            nonlocal stopping
            stopping = True
            wake.set()

        async def close() -> None:
            await reader

        return Subscription(queue, cancel, close)
