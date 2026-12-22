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
"""Per-game content-derived page contracts for HTTP and socket traffic, and the routes pages call."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Coroutine

from fastapi import APIRouter, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from miai.server import CONTRACT_OWNERS, GAMES
from miai.server.errors import error_envelope
from miai.server.revision import ROOT
from miai.server.wire import ErrorEnvelope

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

MIAI_ROOT = ROOT / "miai"


def contract_path(owner: str) -> Path:
    """The committed contract of a registered owner."""
    if owner not in CONTRACT_OWNERS:
        raise ValueError(f"Unknown contract owner {owner!r}.")
    return MIAI_ROOT / owner / "contract.json"


def servers_path(game: str) -> Path:
    """Which of the game's services serves each of its page routes: kept apart from the contract, so that moving a route
    to another service changes no page's identity."""
    if game not in GAMES:
        raise ValueError(f"Unknown game {game!r}.")
    return MIAI_ROOT / game / "servers.json"


def identity_for(game: str) -> str:
    """The game's protocol identity: the SHA-256 of its committed contract's bytes."""
    return hashlib.sha256(contract_path(game).read_bytes()).hexdigest()


OUTDATED = json.dumps(error_envelope("page_outdated", "Reload this page to continue.")).encode()


class PageProtocol:
    """Identify HTTP answers with one game's contract before a page decodes their bodies; sockets use hello. A page
    names its own contract in the same header; a request naming another is refused before it is handled, so the page
    can safely send it again once the contracts match. Requests that name none (scripts, Action API clients) are
    handled as they are."""

    def __init__(self, app: ASGIApp, *, protocol: str) -> None:
        self.app = app
        self.protocol = protocol.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            asked = dict(scope["headers"]).get(b"x-miai-protocol")
            if asked is not None and asked != self.protocol:
                await send(dict(type = "http.response.start", status = 409, headers = [
                    (b"content-type", b"application/json"), (b"content-length", str(len(OUTDATED)).encode()),
                    (b"x-miai-protocol", self.protocol)]))
                await send(dict(type = "http.response.body", body = OUTDATED))
                return

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], (b"x-miai-protocol", self.protocol)]
            await send(message)
        await self.app(scope, receive, sending)


class PageRoute(APIRoute):
    """A route a page calls. Its return annotation is its declared answer, which FastAPI validates and serializes;
    every refusal it gives is the error envelope, including the coded ``invalid_request`` for a malformed request.
    A game's contract is derived from its page routes (``miai.server.contract``)."""

    def __init__(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        kwargs["responses"] = {**kwargs["responses"], "default": {"model": ErrorEnvelope}}
        super().__init__(path, endpoint, **kwargs)
        if self.response_model is None:
            raise TypeError(f"The page route {path} declares no answer.")

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_page_request(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError as error:
                first = error.errors()[0]
                where = ".".join(str(part) for part in first["loc"])
                return JSONResponse(error_envelope("invalid_request", f"{where}: {first['msg']}"), status_code = 422)

        return handle_page_request


class PageRouter(APIRouter):
    """Carries every route a page calls."""

    def __init__(self) -> None:
        super().__init__(route_class = PageRoute)


__all__ = [
    "CONTRACT_OWNERS",
    "GAMES",
    "OUTDATED",
    "PageProtocol",
    "PageRoute",
    "PageRouter",
    "contract_path",
    "identity_for",
    "servers_path",
]
