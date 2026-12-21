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
"""The public web edition's gate: what passes, what is refused, and that no visitor's address reaches the app."""

from __future__ import annotations

import asyncio
import ipaddress

from miai.riichi.web.gate import Gate, MAX_BODY, SOCKETS_EACH, Pace, Visitors

ORIGIN = "https://miai.example"
REVIEW = "0123456789abcdef0123"


def ask(gate: Gate, method: str, path: str, headers: dict[str, str] | None = None):
    sent = []

    async def receive():
        return dict(type = "http.request", body = b"", more_body = False)

    async def send(message):
        sent.append(message)

    raw = [(key.encode(), value.encode()) for key, value in (headers or {}).items()]
    asyncio.run(gate(dict(type = "http", method = method, path = path, headers = raw), receive, send))
    return sent[0]["status"], dict(sent[0]["headers"])


def recording():
    seen = []

    async def app(scope, receive, send):
        seen.append(scope)
        await send(dict(type = "http.response.start", status = 200, headers = [(b"access-control-allow-origin", b"*")]))
        await send(dict(type = "http.response.body", body = b"{}"))

    return app, seen


POST = {"origin": ORIGIN, "content-length": "2", "cf-connecting-ip": "203.0.113.7"}


def test_only_the_pages_routes_pass():
    app, seen = recording()
    gate = Gate(app, origin = ORIGIN)
    for path in ("/api/local/reviews", "/api/act", "/docs", "/openapi.json", "/", "/api/reviews/../local/x", "/api/reviews/short"):
        assert ask(gate, "GET", path)[0] == 404
        assert ask(gate, "POST", path, POST)[0] == 404
    assert not seen
    assert ask(gate, "GET", f"/api/reviews/{REVIEW}")[0] == 200
    assert ask(gate, "DELETE", f"/api/reviews/{REVIEW}")[0] == 404


def test_a_post_needs_the_pages_origin_and_a_small_body():
    app, seen = recording()
    gate = Gate(app, origin = ORIGIN)
    assert ask(gate, "POST", "/api/reviews", POST | {"origin": "https://other.example"})[0] == 403
    assert ask(gate, "POST", "/api/reviews", {"origin": ORIGIN})[0] == 411
    assert ask(gate, "POST", "/api/reviews", POST | {"content-length": str(MAX_BODY + 1)})[0] == 413
    assert not seen
    status, headers = ask(gate, "POST", "/api/reviews", POST)
    assert status == 200 and headers[b"access-control-allow-origin"] == ORIGIN.encode()
    assert b"access-control-allow-origin" not in ask(gate, "GET", "/api/human-check", {"origin": "https://other.example"})[1]


def test_no_address_reaches_the_app():
    app, seen = recording()
    gate = Gate(app, origin = ORIGIN)
    ask(gate, "POST", "/api/reviews", POST | {"x-visitor": "198.51.100.9", "x-forwarded-for": "203.0.113.7", "cookie": "a=b"})
    sent = b" ".join(key + b"=" + value for key, value in seen[0]["headers"])
    assert b"203.0.113.7" not in sent and b"198.51.100.9" not in sent and b"cookie" not in sent
    ipaddress.ip_address(dict(seen[0]["headers"])[b"x-visitor"].decode())


def test_a_visitors_name_lasts_a_day_and_covers_its_network():
    now = [0.]
    names = Visitors(lambda: now[0])
    first = names.name("203.0.113.7")
    assert names.name("203.0.113.7") == first != names.name("203.0.113.8")
    assert names.name("2001:db8:1:2::1") == names.name("2001:db8:1:2:ffff::9") != names.name("2001:db8:1:3::1")
    now[0] = 86400.
    assert names.name("203.0.113.7") != first


def test_pace_forgets_after_its_window():
    now = [0.]
    pace = Pace(lambda: now[0])
    assert [pace.allows("a", "review", 2, 60) for _ in range(3)] == [True, True, False]
    assert pace.allows("b", "review", 2, 60)
    now[0] = 60.
    assert pace.allows("a", "review", 2, 60)


def test_sockets_are_counted_per_visitor():
    async def run() -> list[int]:
        done, closed = asyncio.Event(), []

        async def app(scope, receive, send):
            await done.wait()

        async def receive():
            return dict(type = "websocket.connect")

        async def send(message):
            closed.append(message["code"])

        gate = Gate(app, origin = ORIGIN)
        scope = dict(type = "websocket", path = "/ws/rooms/ABC123", headers = [(b"origin", ORIGIN.encode())])
        open_ = [asyncio.create_task(gate(scope, receive, send)) for _ in range(SOCKETS_EACH)]
        await asyncio.sleep(0)
        await gate(scope, receive, send)
        await gate(dict(scope, headers = []), receive, send)
        done.set()
        await asyncio.gather(*open_)
        assert not gate.sockets
        return closed

    assert asyncio.run(run()) == [1008, 1008]


def test_only_the_page_itself_announces_a_visitor():
    app, _ = recording()
    arrived = []
    gate = Gate(app, origin = ORIGIN, arrival = lambda: arrived.append(1))
    ask(gate, "GET", "/api/human-check", {"origin": "https://other.example"})
    ask(gate, "GET", f"/api/reviews/{REVIEW}", {"origin": ORIGIN})
    assert not arrived
    ask(gate, "GET", "/api/human-check", {"origin": ORIGIN})
    assert arrived
