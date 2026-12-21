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
"""The only door a public web edition has: everything a visitor sends passes here before the viewer's own app.

The page is served elsewhere (Cloudflare Pages), and this server listens on 127.0.0.1 behind a tunnel. The gate lets
through the routes the page calls and nothing else, from the page's own origin, within a size and a pace per visitor.
A visitor's address is never kept: it becomes a keyed digest that changes every day, and only that reaches the app.
"""

from __future__ import annotations

from collections import OrderedDict, deque
import hashlib
import hmac
import ipaddress
import re
import secrets
import time
from typing import Callable

ID, CODE = r"[0-9a-f]{20}", r"[A-Z0-9]{6}"
READS = tuple(re.compile(path) for path in (
    r"/api/human-check", r"/api/commands", rf"/api/reviews/{ID}(?:/copy)?", rf"/api/review-logs/{ID}", rf"/api/rooms/{CODE}",
    rf"/log/{ID}",
))
# Work a visitor asks for, with how many an address may ask in an hour. The day's own allowances are the app's (limits.py).
WRITES = tuple((re.compile(path), kind, hourly) for path, kind, hourly in (
    (r"/api/logs", "link", 30),
    (r"/api/reviews", "review", 40),
    (rf"/api/reviews/{ID}/simulate", "review", 40),
    (rf"/api/reviews/{ID}/take-over", "table", 20),
    (rf"/api/reviews/{ID}/copy", "copy", 240),
    (r"/api/rooms", "table", 20),
    (rf"/api/rooms/{CODE}/(?:leave|log|review)", "seat", 120),
    (r"/api/edits/review", "edit", 120),
    (r"/api/edits/check", "check", 1200),
))
SOCKET = re.compile(rf"/ws/rooms/{CODE}")
MAX_BODY = 1 << 20
READS_A_MINUTE = 600
SOCKETS_EACH, SOCKETS_ALL = 4, 60
ADDRESSES_KEPT = 20000
EXPOSED = b"x-miai-protocol, x-miai-retry, retry-after"
ALLOWED = b"content-type, x-miai-protocol, x-miai-receipt, x-human-check"


class Visitors:
    """Names an address by a digest nobody can turn back into it once the day's key is gone."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock, self.day, self.key = clock, None, b""

    def name(self, address: str) -> str:
        day = int(self.clock() // 86400)
        if day != self.day:
            self.day, self.key = day, secrets.token_bytes(32)
        try:
            ip = ipaddress.ip_address(address.strip())
        except ValueError:
            network = "unknown"
        else:
            # One household holds a whole IPv6 /64.
            network = str(ipaddress.ip_network((ip, 64), strict = False)) if ip.version == 6 else str(ip)
        digest = hmac.new(self.key, network.encode(), hashlib.sha256).digest()
        # The app reads an address, so the name is one: in fd00::/8, which no visitor comes from.
        return str(ipaddress.IPv6Address(b"\xfd" + digest[:15]))


class Pace:
    """How many times each name did each kind of thing within the last window."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock, self.seen = clock, OrderedDict()

    def allows(self, name: str, kind: str, limit: int, seconds: float) -> bool:
        now, key = self.clock(), (name, kind)
        times = self.seen.setdefault(key, deque())
        self.seen.move_to_end(key)
        while len(self.seen) > ADDRESSES_KEPT:
            self.seen.popitem(last = False)
        while times and times[0] <= now - seconds:
            times.popleft()
        if len(times) >= limit:
            return False
        times.append(now)
        return True


class Gate:
    def __init__(self, app, *, origin: str, visitors: Visitors | None = None, pace: Pace | None = None,
                 room: Callable[[], bool] = lambda: True, arrival: Callable[[], None] = lambda: None) -> None:
        """``room``: whether the disk still holds what new work would keep. ``arrival``: told that somebody opened the page."""
        self.app, self.origin, self.room, self.arrival = app, origin.encode(), room, arrival
        self.visitors, self.pace = visitors or Visitors(), pace or Pace()
        self.sockets: dict[str, int] = {}

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            await self.http(scope, receive, send)
        elif scope["type"] == "websocket":
            await self.socket(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    def cors(self, scope) -> list[tuple[bytes, bytes]]:
        shared = [(b"vary", b"origin")]
        if dict(scope["headers"]).get(b"origin") == self.origin:
            shared += [(b"access-control-allow-origin", self.origin), (b"access-control-expose-headers", EXPOSED)]
        return shared

    async def answer(self, scope, send, status: int, code: str | None = None, *, more = ()) -> None:
        """A refusal in the page's own error envelope, so it is shown in the visitor's language."""
        body = b"" if code is None else b'{"detail":{"code":"%s","message":"%s","params":{}}}' % (code.encode(), code.encode())
        headers = [(b"content-length", str(len(body)).encode()), *self.cors(scope), *more]
        if body:
            headers.append((b"content-type", b"application/json"))
        await send(dict(type = "http.response.start", status = status, headers = headers))
        await send(dict(type = "http.response.body", body = body))

    def visitor(self, scope) -> tuple[str, list[tuple[bytes, bytes]]]:
        headers = dict(scope["headers"])
        name = self.visitors.name(headers.get(b"cf-connecting-ip", b"").decode("latin-1"))
        # Whatever names the visitor's address stops here.
        dropped = (b"x-visitor", b"x-real-ip", b"x-forwarded-for", b"true-client-ip", b"cookie", b"forwarded")
        kept = [(key, value) for key, value in scope["headers"] if key not in dropped and not key.startswith(b"cf-")]
        return name, [*kept, (b"x-visitor", name.encode())]

    async def http(self, scope, receive, send) -> None:
        path, method, headers = scope["path"], scope["method"], dict(scope["headers"])
        if path == "/up" and method in ("GET", "HEAD"):
            return await self.answer(scope, send, 204, more = [(b"cache-control", b"no-store")])
        if path == "/api/page-problems":
            return await self.answer(scope, send, 204)
        if method == "OPTIONS":
            return await self.answer(scope, send, 204, more = [
                (b"access-control-allow-methods", b"GET, POST"), (b"access-control-allow-headers", ALLOWED),
                (b"access-control-max-age", b"86400")])
        name, forwarded = self.visitor(scope)
        if method == "GET" and any(route.fullmatch(path) for route in READS):
            if not self.pace.allows(name, "read", READS_A_MINUTE, 60):
                return await self.answer(scope, send, 429, "review_queue_full")
            if path == "/api/human-check" and headers.get(b"origin") == self.origin:
                self.arrival()
        elif method == "POST" and (asked := next((row for row in WRITES if row[0].fullmatch(path)), None)):
            if headers.get(b"origin") != self.origin:
                return await self.answer(scope, send, 403, "invalid_request")
            length = headers.get(b"content-length", b"")
            if not length.isdigit():
                return await self.answer(scope, send, 411, "invalid_request")
            if int(length) > MAX_BODY:
                return await self.answer(scope, send, 413, "log_too_long")
            if not self.room():
                return await self.answer(scope, send, 503, "service_unavailable")
            if not self.pace.allows(name, asked[1], asked[2], 3600):
                return await self.answer(scope, send, 429, "review_limit")
        else:
            return await self.answer(scope, send, 404, "invalid_request")

        async def sending(message) -> None:
            if message["type"] == "http.response.start":
                kept = [(key, value) for key, value in message["headers"]
                        if not key.lower().startswith(b"access-control-") and key.lower() not in (b"vary", b"server")]
                message = dict(message, headers = [*kept, *self.cors(scope), (b"x-content-type-options", b"nosniff")])
            await send(message)

        await self.app(dict(scope, headers = forwarded), receive, sending)

    async def socket(self, scope, receive, send) -> None:
        name, forwarded = self.visitor(scope)
        if (SOCKET.fullmatch(scope["path"]) is None or dict(scope["headers"]).get(b"origin") != self.origin
                or self.sockets.get(name, 0) >= SOCKETS_EACH or sum(self.sockets.values()) >= SOCKETS_ALL):
            await receive()
            return await send(dict(type = "websocket.close", code = 1008))
        self.sockets[name] = self.sockets.get(name, 0) + 1
        try:
            await self.app(dict(scope, headers = forwarded), receive, send)
        finally:
            self.sockets[name] -= 1
            if not self.sockets[name]:
                del self.sockets[name]
