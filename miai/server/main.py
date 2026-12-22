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
"""Serve an application for the lifetime of its game resources."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
import socket
from pathlib import Path
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI

from miai.requests.middleware import RequestLogMiddleware
from miai.server.lifecycle import GameServer


def served(app: FastAPI) -> RequestLogMiddleware:
    """Capture each HTTP and WebSocket exchange, including FastAPI error responses."""
    return RequestLogMiddleware(app, service = app.state.request_service, sender = app.state.request_log)


def install_lifespan(game: GameServer) -> None:
    """Run router tasks inside the lifetime of their warmed backend and room subscriptions."""
    router = game.app.router
    routes = router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with game.started(), routes(app):
            yield

    router.lifespan_context = lifespan


def serve(game: GameServer, *, host: str, port: int, uds: str | None, log_level: str) -> None:
    """Each production process owns a distinct Unix socket. Development uses TCP.

    Uvicorn starts listening after the lifespan has opened, closes WebSockets with
    1012 on shutdown and drains in-flight HTTP requests before exiting the lifespan.
    """
    from miai.server.revision import running_commit

    app = game.app
    app.state.served_commit = running_commit()
    install_lifespan(game)
    server = uvicorn.Server(uvicorn.Config(served(app), host = host, port = port, log_level = log_level, lifespan = "on"))
    if uds is None:
        server.run()
        return
    path = Path(uds)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        # Binding reserves the instance name. Only Uvicorn calls listen, after warm-up.
        listener.bind(uds)
        identity = path.stat()
        try:
            path.chmod(0o660)
            server.run(sockets = [listener])
        finally:
            if path.exists() and os.path.samestat(path.stat(), identity):
                path.unlink()
