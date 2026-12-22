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
"""Publish table commands and leave the result to the browser or its room socket."""

from __future__ import annotations

import asyncio
import hashlib
import time

from starlette.responses import Response

from miai.server.broker.client import BrokerUnavailable, Publisher
from miai.server.broker.messages import Message
from miai.server.broker.schemas import Body, Schemas
from miai.server.room_store import RoomStore


class TableCommandsBase:
    """Shared producer for the four table queues. A websocket request names exactly one submission."""

    def __init__(self, client: Publisher | None, *, queue: str, kind: str, schemas: Schemas) -> None:
        self.client = client
        self.queue = queue
        self.kind = kind
        self.schemas = schemas

    def connect(self, client: Publisher) -> None:
        if self.client is not None:
            raise RuntimeError(f"{type(self).__name__} is already connected.")
        self.client = client

    def disconnect(self, client: Publisher) -> None:
        if self.client is client:
            self.client = None

    def publisher(self) -> Publisher:
        if self.client is None:
            raise BrokerUnavailable(f"The {self.queue} publisher is not connected.")
        return self.client

    def message_id(self, op: str, request_id: str, code: str) -> str:
        digest = hashlib.sha256(f"{self.queue}:{op}:{code}:{request_id}".encode()).hexdigest()[:32]
        return f"table:{op}:{digest}"

    def message(self, body: Body, *, request_id: str, code: str) -> Message:
        return Message(self.message_id(body.op, request_id, code), request_id, time.time(), self.kind, body, schemas = self.schemas)

    async def accept(self, store: RoomStore, body: Body, *, request_id: str, code: str) -> Response:
        message = self.message(body, request_id = request_id, code = code)
        return await store.commands.accept(self.queue, message)

    async def submit(self, store: RoomStore, body: Body, *, request_id: str) -> None:
        message = Message(request_id, request_id, time.time(), self.kind, body, schemas = self.schemas)
        await store.commands.submit(self.publisher(), self.queue, message)

    async def submit_move(
        self, store: RoomStore, body: Body, *, token: str, seat: str, decision_key: str,
        action: object, submission: str, request_id: str,
    ) -> None:
        message = Message(submission, request_id, time.time(), self.kind, body, schemas = self.schemas)
        row = await asyncio.to_thread(
            store.stage_move, self.queue, message, token = token, seat = seat,
            decision_key = decision_key, action = action,
        )
        if row is not None:
            await store.commands.outbox.dispatch(self.publisher(), row)
