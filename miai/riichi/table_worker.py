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
"""The Riichi live-table worker: owns game rules, live sessions, and SQLite room state.

Thin ``riichi-server`` gateways forward room mutations (open, take-over, player moves,
leave) over ``riichi.table.cmd.v4`` and subscribe to ``events`` topic notifications
(``room.riichi.*``). Authoritative room metadata, event journals, and per-seat views live in
Riichi's SQLite database so both the gateway and this worker restart with zero lost games.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import AsyncIterator, Callable

from miai.riichi.game_logs import GameLogs
from miai.riichi.messages import (
    Kind,
    TableAction,
    TableCommand,
    TableFromReview,
    TableLeave,
    TableOpen,
)
from miai.riichi.miai_seats import MiaiSeats
from miai.riichi.review_requests import STATUS
from miai.riichi.seat_tasks import SEAT_QUEUE, SeatTasks
from miai.riichi.table_commands import TABLE_QUEUE, table_bots
from miai.riichi.tables import TableCreation, TableService, TableWorker
from miai.server.broker.client import Transport
from miai.server.broker.commands import CommandError
from miai.server.broker.messages import Message
from miai.server.errors import PlayerError
from miai.server.broker.runtime import Runtime
from miai.server.broker.worker import Worker
from miai.server.room_bus import RoomBus
from miai.server.room_store import RoomStore
from miai.server.seats.turns import Decisions
from miai.server.table_worker import (
    serving, TableHandler, TableWorkerProcess,
)


log = logging.getLogger("miai.riichi.table_worker")

POOL = "table"


class TableCommandHandler(TableHandler[TableService]):
    """Dispatches strict ``TableCommand`` deliveries onto :class:`TableService`."""

    kind = Kind.TABLE
    openings = (TableOpen, TableFromReview)

    async def _run(self, message: Message, id: str) -> dict:
        body = message.body
        if type(body) is not TableCommand:
            raise ValueError("A Riichi table message needs a strict TableCommand body.")
        args = body.args
        try:
            if isinstance(args, self.openings):
                creation = TableCreation(id)
                if type(args) is TableOpen:
                    return await self.service.open(
                        mode = args.mode, length = args.length, style = args.style, display_name = args.display_name,
                        client = args.client, creation = creation,
                    )
                return await self.service.from_review(
                    events = args.events, at = args.at, belief = args.belief, seat = args.seat, style = args.style,
                    names = args.names, source_length = args.source_length, review = args.review,
                    client = args.client, creation = creation,
                )
            if type(args) is TableAction:
                return await self.action(args.code, id)
            if type(args) is TableLeave:
                return await serving(self.service, args.code, self.service.leave(code = args.code, created_at = args.created_at))
        except PlayerError as error:
            raise CommandError(error, STATUS.get(error.code, 400), None) from None
        raise ValueError(f"Unsupported TableCommand args {type(args).__name__}.")

    async def notify(self, message: Message, answer: dict) -> None:
        args = message.body.args
        if isinstance(args, TableAction):
            await self.service.bus.publish(self.service.store.game, args.code)


@asynccontextmanager
async def table_resources(
    runtime: Runtime,
    client: Transport,
    worker_id: str,
    *,
    identity: str,
    seats: MiaiSeats,
    bus: RoomBus,
    make_service: Callable[..., TableService],
    make_handler: Callable[[TableService], TableCommandHandler],
) -> AsyncIterator[TableWorkerProcess]:
    game = runtime.games["riichi"]
    if game.jobs is not None:
        raise ValueError("Riichi table worker runs without a review job table.")
    settings = game.settings
    pool = runtime.topology.pools[POOL]
    database = Path(settings["database"])
    store = RoomStore(database, table_queue = TABLE_QUEUE, decision_field = "turn")
    seat_tasks = SeatTasks(Decisions(store.commands, client, SEAT_QUEUE, table_queue = store.table_queue))
    from mikiri import MikiriLibrary
    from miai.riichi.model_packages import library_path

    service = make_service(
        library = MikiriLibrary(library_path(settings)),
        store = store,
        bus = bus,
        seat_tasks = seat_tasks,
        request_id = runtime.events.sender.request_id,
        bots_by_players = table_bots(settings),
        directory = Path(settings["table_dir"]),
        logs = GameLogs(Path(settings["game_log_dir"])),
        faults = game.faults,
        min_available_mb = int(settings.get("table_min_available_mb", 2048)),
        worker = TableWorker(),
        seats = seats,
    )
    handler = make_handler(service)
    worker = Worker(
        client,
        POOL,
        worker_id,
        jobs = None,
        faults = game.faults,
        handlers = {queue: handler.handlers() for queue in pool.queues},
        schemas = runtime.schemas,
        warm_up = service.warm_up,
        identity = identity,
        state = {},
    )
    process = TableWorkerProcess(
        worker,
        service,
        idle_ttl_seconds = float(settings.get("idle_ttl_seconds", 1800.0)),
        sweep_interval_seconds = float(settings.get("sweep_interval_seconds", 300.0)),
        label = "Riichi",
        logger = log,
    )
    try:
        yield process
    finally:
        await service.stop()
        store.close()
