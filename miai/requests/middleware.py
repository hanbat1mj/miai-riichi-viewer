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
"""Record local request metadata. Only Action API statistics need bodies."""

from __future__ import annotations

from miai.requests.capture import RequestCapture, identify_response
from miai.requests.identity import facts, scope_facts
from miai.requests.record import SCHEMA

REQUEST_CAP = 1024 * 1024
RESPONSE_CAP = 65536


def route_name(scope: dict) -> str:
    route = scope.get("route")
    return route.path if route is not None else "<unmatched>"


class RequestLogMiddleware(RequestCapture):
    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        noted = scope_facts(scope)
        request_id = noted["request_id"] = self.sender.request_id()
        started = self.monotonic()
        if scope["type"] == "websocket":
            def fields() -> dict:
                values = dict(route = route_name(scope))
                if "error_code" in noted:
                    values["error_code"] = noted["error_code"]
                return values

            await self.record_socket(scope, receive, send, noted, request_id, started, fields)
            return
        action = scope["method"] == "POST" and scope["path"] in self.sender.query_routes
        status = None
        request_body, response_body = bytearray(), bytearray()
        request_bytes = response_bytes = 0

        async def receiving():
            nonlocal request_bytes
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                request_bytes += len(body)
                if request_bytes <= REQUEST_CAP:
                    request_body.extend(body)
            return message

        async def sending(message):
            nonlocal status, response_bytes
            if message["type"] == "http.response.start":
                status = message["status"]
                message = identify_response(message, request_id)
            elif action and message["type"] == "http.response.body":
                body = message.get("body", b"")
                response_bytes += len(body)
                if response_bytes <= RESPONSE_CAP:
                    response_body.extend(body)
            await send(message)

        try:
            await self.app(scope, receiving if action else receive, sending)
        finally:
            record = dict(v = SCHEMA, t = round(self.sender.clock(), 3), kind = "app", service = self.service,
                          request_id = request_id, method = scope["method"], route = route_name(scope), status = status,
                          handler_s = round(self.monotonic() - started, 6))
            for key in ("fault", "refused", "query_count"):
                if key in noted:
                    record[key] = noted[key]
            if action and status == 200 and request_bytes <= REQUEST_CAP and response_bytes <= RESPONSE_CAP:
                self.sender.send(record, bytes(request_body), bytes(response_body))
            else:
                self.sender.send(record)
