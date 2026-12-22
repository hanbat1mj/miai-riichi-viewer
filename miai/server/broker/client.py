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
"""Queue publication and delivery contracts used by the workers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import sqlite3
from typing import TYPE_CHECKING, Awaitable, Callable, Protocol

from miai.server.broker.messages import Envelope, Message, MessagePriority
from miai.server.broker.schemas import PROBE, Schemas
from miai.server.broker.events import JobEvents
from miai.server.broker.topology import Topology


if TYPE_CHECKING:
    from miai.server.broker.outbox import Outbox


class BrokerUnavailable(RuntimeError):
    pass


@dataclass(frozen = True)
class Subscription:
    name: str
    cancel: Callable[[], Awaitable[None]]
    close: Callable[[], Awaitable[None]]


class InvalidPublication(ValueError):
    """The message cannot reach this destination. The broker has not accepted it."""


class Publisher(Protocol):
    topology: Topology
    events: JobEvents
    schemas: Schemas

    async def publish_pending(self, outbox: Outbox, row: sqlite3.Row, message: Message, *,
                              priority: MessagePriority) -> None: ...


def publication_fields(client: Publisher, queue: str, message: Message) -> dict:
    """Classify before sending so a later logging failure cannot masquerade as a bad row."""
    if queue not in client.topology.queues:
        raise InvalidPublication(f'Unknown broker queue {queue}.')
    try:
        return {} if message.kind == PROBE else client.events.message_fields(queue, message)
    except (ValueError, KeyError, TypeError) as error:
        raise InvalidPublication(str(error)) from error


class Incoming(Protocol):
    """Workers check the committed step before reading a job's body."""

    @property
    def message_id(self) -> str | None: ...

    @property
    def body(self) -> bytes: ...

    @property
    def attempt(self) -> int: ...

    @property
    def priority(self) -> MessagePriority: ...

    @property
    def job_step(self) -> int: ...

    def envelope(self, *, schemas: Schemas) -> Envelope: ...
    async def ack(self) -> None: ...
    async def reject(self) -> None: ...
    async def requeue(self) -> None: ...


class Transport(Publisher, Protocol):
    async def subscribe(self, queue: str, handler: Callable[[Incoming], Awaitable[None]], *, prefetch: int, tag: str,
                        failure: asyncio.Future[Exception]) -> Subscription: ...
