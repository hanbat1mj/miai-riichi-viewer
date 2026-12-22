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
"""Riichi stateless table gateway, editor and action backend; reviews and links use the gateway."""

from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from functools import partial
from typing import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI, Request, Response

from miai.requests.sender import RequestLogSender
from miai.requests.store import RequestStore
from miai.riichi.backend import Backend
from miai.riichi.branch_deals import draw_deal, system_shuffle

from miai.riichi.analysis_routes import install_analysis, install_capabilities, open_gateway
from miai.riichi.review_requests import LinkCounters
from miai.riichi.server.review_logs import install_review_logs
from miai.riichi.server.room_routes import PLAYER_PATHS, TableGatewayAdapter, install_room_routes
from miai.riichi.server.action_options import install_actions
from miai.riichi.table_commands import TableGateway
from miai.server.inference import BATCH_SECONDS
from miai.server.lifecycle import GameServer
from miai.server.page_problems import SOURCE_MAPS, SourceMaps, build_page_problem_router
from miai.server.protocol import PageRouter
from miai.server.room_bus import RoomBus
from miai.server.room_gateway import build_room_gateway


def create_app(
    *,
    request_log: RequestLogSender,
    request_store: RequestStore,
    backend: Backend,
    read_link: Callable[[Request, str], Awaitable[Response]],
    tables: TableGateway,
    room_bus: RoomBus,
) -> GameServer:
    """Serve the desktop table, analysis and Action routes together."""

    faults = backend.faults
    admission = backend.admission
    adapter = TableGatewayAdapter(tables)
    kit = build_room_gateway(
        service = "riichi",
        request_log = request_log,
        title = "Miai Riichi Viewer",
        store = tables.store,
        adapter = adapter,
        faults = faults,
        client_label = admission.client,
        bus = room_bus,
        state = tables,
        state_attr = "tables",
    )
    app = kit.app

    app.state.faults = faults
    app.state.backend = backend
    install_actions(app, backend, request_log = request_log, request_store = request_store,
                    batch_seconds = BATCH_SECONDS)
    install_analysis(app, read_link = read_link)

    page = PageRouter()

    install_review_logs(app)

    install_capabilities(page, dict(site_key = None, majsoul_links = backend.majsoul_links, tenhou_dispatch = False,
                                    health = False))

    install_room_routes(page, app, tables = tables, backend = backend, request_log = request_log)

    app.include_router(page)
    app.include_router(build_page_problem_router(faults, SourceMaps(SOURCE_MAPS / "riichi/frontend/dist/maps")))

    @dataclass
    class RiichiServer:
        app: FastAPI

        @asynccontextmanager
        async def started(self) -> AsyncIterator[None]:
            async with AsyncExitStack() as connections:
                await open_gateway(connections, app, backend, tables = tables, counters = LinkCounters(),
                                   branch_deal = partial(draw_deal, shuffle = system_shuffle))
                await connections.enter_async_context(kit.started())
                yield

    return RiichiServer(app)
