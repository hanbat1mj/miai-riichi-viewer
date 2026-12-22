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
"""Observe the ASGI connection without retaining socket payloads."""

from __future__ import annotations

import time
from typing import Callable

from miai.requests.record import SCHEMA
from miai.requests.sender import RequestLogSender


def identify_response(message: dict, request_id: str) -> dict:
    headers = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"x-request-id"]
    return dict(message, headers = [*headers, (b"x-request-id", request_id.encode("ascii"))])


class RequestCapture:
    def __init__(self, app, *, service: str, sender: RequestLogSender, monotonic = time.monotonic) -> None:
        self.app, self.service, self.sender, self.monotonic = app, service, sender, monotonic

    async def record_socket(self, scope, receive, send, noted: dict, request_id: str, started: float,
                            fields: Callable[[], dict]) -> None:
        counts = dict(messages_in = 0, messages_out = 0)
        close_code, closed_by, opened = 1006, "server", False

        def emit(event):
            self.sender.send(dict(v = SCHEMA, t = round(self.sender.clock(), 3), kind = "ws", service = self.service,
                request_id = request_id, method = "WS", event = event, duration_s = round(self.monotonic() - started, 6),
                close_code = close_code, closed_by = closed_by, **counts, **fields()))

        async def receiving():
            nonlocal close_code, closed_by
            message = await receive()
            if message["type"] == "websocket.receive":
                counts["messages_in"] += 1
            elif message["type"] == "websocket.disconnect":
                close_code, closed_by = message.get("code", 1000), "client"
            return message

        async def sending(message):
            nonlocal close_code, closed_by, opened
            if noted.get("accepted") and not opened:
                opened = True
                emit("open")
            if message["type"] == "websocket.send":
                counts["messages_out"] += 1
            elif message["type"] == "websocket.close":
                close_code, closed_by = message.get("code", 1000), "server"
            await send(message)

        try:
            await self.app(scope, receiving, sending)
        finally:
            if not opened:
                emit("refused")
            emit("close")
