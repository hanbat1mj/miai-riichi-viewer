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
"""Serve one private Riichi data directory on loopback."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack, closing, asynccontextmanager, contextmanager, ExitStack
from functools import partial
import os
from pathlib import Path
import sqlite3
import urllib.request
from typing import AsyncIterator, Callable, Iterator, Literal

from fastapi.staticfiles import StaticFiles

from miai.server.file_io import file_lock as lock_descriptor
from miai.requests.middleware import facts
from miai.requests.store import RequestStore
from miai.riichi.local.analysis import (DesktopAdmission, DesktopBackend, DesktopHandlers, DesktopPrepare, Engines,
                                        install_model_routes, read_desktop_link)
from miai.riichi.analysis_routes import read_tenhou
from miai.riichi.local.bot_connection import Connections
from miai.riichi.broker_game import RIICHI
from miai.riichi.game_logs import GameLogs, GameSources
from miai.riichi.local.majsoul import PendingReads, install_delivery
from miai.riichi.local.opponents import Bindings, DesktopTables, TableOpponents
from miai.riichi.local.packages import installed
from miai.riichi.local.records import LocalSender, logging_to
from miai.riichi.pool_descriptor import load_models, publish_models
from miai.riichi.review_store import review_stores
from miai.riichi.seat_queries import SeatQueries
from miai.riichi.seat_tasks import SEAT_POOLS
from miai.riichi.seat_worker import assemble_seat_model, SeatHandler, SeatModel, seat_pool
from miai.riichi.miai_seats import MiaiSeats, committed_table_ids_in
from miai.riichi.seat_identity import room_seat_ids_in
from miai.riichi.table_commands import TableGateway, table_bots
from miai.riichi.server.app import PLAYER_PATHS, create_app
from miai.server.spa import mount_spa
from miai.riichi.table_worker import TableCommandHandler, table_resources
from miai.riichi.worker.pools import ReviewModel, analysis_pool, assemble_review_model, preparation_pool
from miai.riichi.worker.stage_messages import MAIN, EDIT
from miai.riichi.worker.records import TenhouRecords, fetch_worker
from miai.riichi.tenhou import TenhouLink
from miai.riichi.worker.tenhou_mjlog import fetch_mjlog
from miai.server.broker.events import JobEvents
from miai.server.broker.jobs import JobTable
from miai.server.broker.local import LocalClient
from miai.server.broker.runtime import Game, Runtime
from miai.server.broker.schemas import Schemas
from miai.server.broker.topology import Topology
from miai.server.broker.worker import ConsumerProcess
from miai.server.faults import Faults
from miai.server.lifecycle import GameServer
from miai.server.main import serve
from miai.server.revision import ROOT, running_commit
from miai.server.room_bus import ClockDelivery, InProcessNotifications
from miai.server.room_store import RoomStore
from miai.server.seats.admission import GC_SECONDS, ORIGINS
from miai.server.database import Database
from miai.server.seats.gc import collect_seats
from miai.server.thread_work import finish_on_cancel, run_threaded


class LocalSeats(MiaiSeats):
    def __init__(self, *, capacity: int, storage: dict) -> None:
        super().__init__(capacity = capacity)
        self.storage = storage

    def admit_in(self, conn: sqlite3.Connection, kind: Literal["table"], requested: int) -> None:
        seats = committed_table_ids_in(conn)
        seats.update(entry.seat_id for entry in self.storage['internal'].list())
        self.check(kind, requested, tables = len(seats))


def external_review_sql(job: Literal['jobs.id', 'local_deliveries.message_id', '?']) -> str:
    """Progress and delivery select the same reader from the immutable engine binding."""
    return f"""EXISTS (SELECT 1 FROM desktop_opponents
                       WHERE seat = 'review/' || {job} AND json_type(binding, '$.endpoint') = 'object')"""


class DesktopJobs(JobTable):
    @staticmethod
    def ahead_condition(target: dict) -> tuple[str, tuple]:
        ahead, values = JobTable.ahead_condition(target)
        same_reader = f"{external_review_sql('jobs.id')} = {external_review_sql('?')}"
        return f"({ahead}) AND {same_reader}", (*values, target['id'])


class DesktopClient(LocalClient):
    # Separate readers, one durable queue. Reopening a profile uses the same
    # immutable binding even if delivery was interrupted before acknowledgement.
    external = {queue: 'external/' + queue for queue in (MAIN, EDIT)}

    def __init__(self, db: Database, topology: Topology, *, events: JobEvents, schemas: Schemas):
        super().__init__(db, topology, events = events, schemas = schemas)
        self.wake.update({name: asyncio.Event() for name in self.external.values()})

    def notify(self, queue: str) -> None:
        super().notify(queue)
        if queue in self.external:
            super().notify(self.external[queue])

    def next_id(self, conn: sqlite3.Connection, queue: str) -> sqlite3.Row | None:
        remote = queue in self.external.values()
        if remote:
            queue = queue.removeprefix('external/')
        elif queue not in self.external:
            return super().next_id(conn, queue)
        external = external_review_sql('local_deliveries.message_id')
        return conn.execute(f'''SELECT id FROM local_deliveries WHERE queue = ? AND {external} = ?
                                ORDER BY priority DESC, id LIMIT 1''', (queue, remote)).fetchone()


class LocalRooms(InProcessNotifications):
    def __init__(self, client: LocalClient) -> None:
        super().__init__()
        self.client = client

    async def dispatch(self, store: RoomStore, output: int, deliver: ClockDelivery) -> None:
        await store.commands.outbox.dispatch(self.client, output)


def fetch_tenhou(link: TenhouLink) -> bytes:
    """Read from Tenhou directly, independently of the system proxy."""
    return fetch_mjlog(link, opener = urllib.request.build_opener(urllib.request.ProxyHandler({})))


async def sweep_seats(storage: dict, opponents: TableOpponents, database: Database) -> None:
    """One collector for all local workers and the Action API, on the hosted cadence."""
    while True:
        await asyncio.sleep(GC_SECONDS)
        await run_threaded(collect_seats, storage, database, room_seat_ids_in)
        await run_threaded(opponents.collect, storage['internal'])


@asynccontextmanager
async def workers(runtime: Runtime, client: DesktopClient, rooms: LocalRooms, storage: dict,
                  analysis: ReviewModel, seats: SeatModel, engines: Engines, admission: MiaiSeats) -> AsyncIterator[None]:
    game = runtime.games['riichi']
    tables = Runtime({'riichi': Game(game.settings, None, game.faults)}, runtime.topology, runtime.events, runtime.schemas)
    worker = runtime.events.sender.boot
    async with asyncio.TaskGroup() as group, AsyncExitStack() as stack:
        async def failed(process: ConsumerProcess) -> None:
            raise await process.consumers.failure

        async def start(process: ConsumerProcess) -> None:
            stack.push_async_callback(process.stop)
            await process.start()
            monitor = group.create_task(failed(process))
            stack.callback(monitor.cancel)

        await start(await stack.enter_async_context(preparation_pool(runtime, client, worker, make_handlers = partial(DesktopPrepare, engines = engines))))

        def warm_review(map_hands: Callable) -> None:
            from riichi_runtime.game.tenhou6 import TenhouGame
            from miai.riichi.worker.warmup import samples

            def warm(sample: tuple[int, TenhouGame]) -> None:
                players, hand = sample
                analysis.reviewer(hand, 0, analysis.library.bots(players)[0])

            map_hands(warm, samples(first_hand = True))

        for pool, queue, warm_up in (('review', MAIN, warm_review), ('edit', EDIT, None)):
            process = await stack.enter_async_context(analysis_pool(
                runtime, client, worker, pool_name = pool, model = analysis, warm_up = warm_up,
                make_handlers = partial(DesktopHandlers, engines = engines)))
            await start(process)
            # A bot awaiting a network reply must never own the local model's slot.
            await process.consumers.subscribe_separately(queue, client.external[queue])
        logs = GameLogs(Path(game.settings["game_log_dir"]))
        sources = stack.enter_context(closing(GameSources(Path(game.settings["database"]), logs)))
        records = TenhouRecords(fetch_tenhou = fetch_tenhou, sources = sources,
                                logs = logs, state = dict(pid = os.getpid()))
        records.record_state()
        await start(fetch_worker(runtime, client, worker, records))
        internal = seats.seats['internal']
        opponents = TableOpponents(internal, engines.bindings, engines.new_id, engines.connections, analysis.library)
        seats.seats['internal'] = opponents
        stack.callback(seats.seats.__setitem__, 'internal', internal)
        stack.callback(opponents.shutdown)
        tables_factory = partial(DesktopTables, bindings = engines.bindings)
        for pool in SEAT_POOLS:
            await start(await stack.enter_async_context(seat_pool(
                tables, client, worker, pool_name = pool, model = seats)))
        await start(await stack.enter_async_context(table_resources(
            tables, client, worker, identity = running_commit(), seats = admission,
            bus = rooms, make_service = tables_factory, make_handler = TableCommandHandler)))
        database = stack.enter_context(closing(Database(Path(game.settings["database"]))))
        collector = group.create_task(sweep_seats(storage, opponents, database))

        async def stop_collector() -> None:
            # The task group reports failures, but exits after the database and opponents close.
            collector.cancel()
            await finish_on_cancel(asyncio.gather(collector, return_exceptions = True))

        stack.push_async_callback(stop_collector)
        stack.callback(opponents.connections.stop)
        yield


@contextmanager
def application(config: dict, sender: LocalSender, frontend: Path | None, *,
                admit: Callable[[Database], DesktopAdmission] | None = None) -> Iterator[GameServer]:
    """The desktop's own server. With no ``frontend`` it is the public web edition's (miai/riichi/web): the page is served
    elsewhere, ``admit`` gives the admission that keeps each visitor's day, links are read only as the web edition reads
    them, and nobody chooses an engine or an external bot."""
    from riichi_runtime.seats.storage import MemoryStorage

    topology = Topology.load()
    faults = Faults(config['faults_dir'], service = 'riichi', request_log = sender)
    events = JobEvents(sender, faults, topology, classifiers = {'riichi': RIICHI.classify}, schemas = RIICHI.schemas)
    with ExitStack() as stack:
        jobs = DesktopJobs(config['database'])
        stack.callback(jobs.close)
        runtime = Runtime({'riichi': Game(config, jobs, faults)}, topology, events, RIICHI.schemas)
        client = DesktopClient(jobs.database, topology, events = events, schemas = RIICHI.schemas)
        rooms = LocalRooms(client)
        storage = {origin: MemoryStorage() for origin in ORIGINS}
        # The application owns native handles outside every consumer and Action request.
        # Each binding creates its own rings and sessions over the same immutable weights.
        with ExitStack() as handles:
            models = load_models(config, handles, with_outcome = "available")
            analysis = assemble_review_model(models, handles)
            stack.callback(analysis.close)
        with ExitStack() as resources:
            seat_model = assemble_seat_model(config, models, storage, resources)
            stack.callback(seat_model.close)
        publish_models(jobs, analysis.hashes)
        config['seat_dir'].mkdir(exist_ok = True)

        admission = LocalSeats(capacity = seat_model.admission.internal_capacity, storage = storage)
        engines = Engines(config['comparisons'], Bindings(jobs.database), catalog_connections = Connections(),
                          connections = Connections(), new_id = sender.request_id)

        engines.sync_catalog(analysis.library)

        @asynccontextmanager
        async def connect() -> AsyncIterator[LocalClient]:
            async with logging_to(config['requests_dir'], sender), workers(runtime, client, rooms, storage, analysis, seat_model, engines, admission):
                yield client

        @asynccontextmanager
        async def action_handler() -> AsyncIterator[SeatHandler]:
            yield SeatHandler.for_model(seat_model, faults)

        seats = SeatQueries(database = config['database'], seat_dir = config['seat_dir'],
                            open_handler = action_handler, batch_limit = 64)
        backend = DesktopBackend(jobs, review_stores(config), topology, faults, connect,
                                 facts, sender.boot, events, seats, GameLogs(config['game_log_dir']),
                                 majsoul_links = config.get('majsoul_links', True),
                                 admission = DesktopAdmission() if admit is None else admit(jobs.database), engines = engines)
        tables = TableGateway.from_settings(config, table_bots(config), admission)
        stack.callback(tables.store.close)
        pending = PendingReads(jobs.database)
        # The web edition reads Mahjong Soul links with its own window (miai/riichi/majsoul.py), never through the site.
        read_link = read_tenhou if frontend is None else partial(read_desktop_link, pending = pending)
        server = create_app(request_log = sender, request_store = RequestStore(config['requests_dir']), backend = backend,
                            tables = tables, room_bus = rooms, read_link = read_link)
        if frontend is None:
            yield server
            return
        install_delivery(server.app, pending)
        install_model_routes(server.app, tables, engines)
        server.app.mount('/media/riichi', StaticFiles(directory = frontend / 'media' / 'riichi'))
        mount_spa(server.app, frontend_dist = str(frontend), routes = [*PLAYER_PATHS, '/settings', '/library'])
        yield server


@contextmanager
def open_viewer(data: Path, models: Path) -> Iterator[GameServer]:
    """Both local launchers hold the same model, storage and request writer lifetime."""
    with (data / 'viewer.lock').open('ab') as lock:
        lock_descriptor(lock.fileno(), wait = False)
        config = installed(data.resolve(), models.resolve())
        with application(config, LocalSender(), ROOT / 'miai/riichi/frontend/dist') as server:
            yield server


def main() -> None:
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument('--data', type = Path, required = True)
    parser.add_argument('--port', type = int, required = True)
    args = parser.parse_args()
    with open_viewer(args.data, args.data / 'models') as server:
        serve(server, host = '127.0.0.1', port = args.port, log_level = 'info', uds = None)


if __name__ == '__main__':
    main()
