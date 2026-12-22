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
"""Private package installation and the assembled offline server with constructed model owners."""

import asyncio
from contextlib import closing, contextmanager, ExitStack
from dataclasses import replace
from functools import partial
import hashlib
from itertools import count
import json
import os
import socket
import sqlite3
from threading import Barrier, Event
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from miai.riichi.tests.test_local_bots import HELLO, PROFILE, choice_engine, listening, receive
from miai.riichi.tests.table_fakes import fixed_branch_deal
from miai.requests.middleware import RequestLogMiddleware
from miai.riichi.local.records import LocalSender
from miai.riichi.local import __main__ as viewer, majsoul, packages
from miai.riichi.local.library import entry as library_entry
from miai.riichi.review_requests import MAJSOUL, game_id
from miai.riichi.local.desktop import bound_socket, desktop_server
from miai.riichi.tables import TableService
from riichi_runtime.seats.decision import SeatConflict, StaleRequest, UnknownSeat
from riichi_runtime.seats.service import SeatService
from riichi_runtime.seats.layout import seat_bytes
from riichi_runtime.game.seat_layout import MAX_SNAPSHOT_BYTES, MAX_ACTION_BYTES
from riichi_runtime.game.mjai_tiles import rules_action, table_reaction
from miai.riichi.tests.seat_process import EventCodec, Seats
from miai.riichi.tests.table_fakes import QUICK, seeded_deal
from miai.riichi.tests.table_seats import simulation
from miai.riichi.tests.test_contract import play_the_hand
from miai.riichi.miai_seats import seat_budget
from miai.riichi.seat_worker import SeatErrors
from miai.server.seats.admission import CachePriority, CACHE_IDLE_SECONDS, IDLE_SECONDS, ORIGINS, SeatAdmission
from miai.riichi.tests.outcomes import FixedReviewModel, library
from miai.riichi.action_examples import sanma_record
from miai.riichi.worker.warmup import SAMPLES
from miai.riichi.tests.test_review_findings import position
from miai.riichi.worker.pools import ReviewModel
from miai.server.broker.commands import digest
from miai.server.broker.compute_time import current
from miai.server.broker.events import JobEvents
from miai.server.broker.worker import Worker
from miai.riichi.broker_game import RIICHI
from miai.riichi.server.room_routes import TableGatewayAdapter
from miai.riichi.wire import CONSTANTS
from miai.server.contract import contract_text, derive_contract, route_servers, shared_contract
from miai.server.contract_ts import render_game
from miai.server.errors import PLAYER_ERROR_CODES, PlayerError
from miai.server.protocol import CONTRACT_OWNERS, GAMES, contract_path, identity_for, servers_path
from miai.server.lifecycle import GameServer
from miai.server.main import install_lifespan

def app_for_test(game: GameServer):
    install_lifespan(game)
    return game.app



@pytest.mark.parametrize('version', ['2612b', '2613', '261222'])
def test_offline_model_set_is_installed_atomically_and_checked_on_reopen(tmp_path, monkeypatch, version):
    source, data = tmp_path / 'source', tmp_path / 'data'
    source.mkdir()
    config = packages.settings(data, data / 'models', '2612')
    assert config['mikiri_bots']['4']['H'] == '4H'
    assert set(config['mikiri_models']) == {'3', '4', '4H'}
    digests = {}
    for players, filename in config['mikiri_models'].items():
        body = f'constructed package for {players}'.encode()
        (source / filename).write_bytes(body)
        digests[players] = hashlib.sha256(body).hexdigest()
    inspected = []
    monkeypatch.setattr(packages, 'packages', lambda config: inspected.append(config["mikiri_models"]))
    with pytest.raises(ValueError, match = 'Wrong digest'):
        packages.install(data, source, {**digests, '4': '0' * 64}, version)
    assert not config['checkpoint'].exists() and not inspected
    packages.install(data, source, digests, version)
    expected = json.loads((config['checkpoint'] / 'sha256.json').read_text())
    profile = tmp_path / 'profile'
    opened = packages.installed(profile, data / 'models')
    assert opened['bot_version'] == version
    assert opened['database'] == profile / 'library' / 'riichi.sqlite'
    assert opened['comparisons'] == profile / 'comparisons.json'
    assert opened['checkpoint'] == data / 'models'
    assert inspected == [config["mikiri_models"]] * 2
    (config['checkpoint'] / config['mikiri_models']['3']).write_bytes(b'corrupt')
    with pytest.raises(ValueError, match = 'Wrong digest'):
        packages.verify(config, expected)


@pytest.mark.parametrize('fail', [False, True])
def test_distinct_packages_load_together_and_close_once(tmp_path, monkeypatch, fail):
    from miai.riichi.pool_descriptor import load_models
    from riichi_runtime.game.mikiri_model import MikiriModel
    from riichi_runtime.game.table_rules import TABLES

    config = packages.settings(tmp_path, tmp_path / 'models', '2612')
    keys = {filename: key for key, filename in config['mikiri_models'].items()}
    together = Barrier(len(keys), timeout = 5)
    closed = []

    def load(path, *, library, with_outcome):
        key = keys[path.name]
        together.wait()
        if fail and key == '3':
            raise ValueError('broken model')
        players = int(key[0])
        return SimpleNamespace(players = players, identity = SimpleNamespace(encoding = TABLES[players].encoding),
                               close = lambda: closed.append(key))

    monkeypatch.setattr(MikiriModel, 'load', load)
    with ExitStack() as handles:
        if fail:
            with pytest.raises(ValueError, match = 'broken model'):
                load_models(config, handles, with_outcome = "available")
        else:
            models = load_models(config, handles, with_outcome = "available")
            assert models[3, 'A'] is models[3, 'C']
            assert models[4, 'A'] is models[4, 'C']
            assert models[4, 'A'] is not models[4, 'H']
        assert closed == []
    assert closed == (['4H', '4'] if fail else ['4H', '4', '3'])


def test_shared_packages_bind_each_seat_route_to_its_own_storage(monkeypatch):
    from miai.server.revision import ROOT
    from riichi_runtime.rules.errors import MahjongInputError

    def model(players):
        return SimpleNamespace(identity = SimpleNamespace(at_pin = lambda pin: (players, pin)),
                               seat_bytes = SimpleNamespace(state_bytes = 1 << 18, cache_bytes = 1 << 18))

    def actor(model, *, storage, identity):
        return SimpleNamespace(model = model, storage = storage, identity = identity)

    monkeypatch.setattr('riichi_runtime.game.mikiri_seat_service.MikiriSeats', actor)
    monkeypatch.setattr('miai.riichi.pool_descriptor.model_hashes', lambda models: {})
    three, four = model(3), model(4)
    models = {(3, 'B'): three, (4, 'A'): four, (4, 'C'): four}
    storage = {origin: object() for origin in ORIGINS}
    config = dict(seat_dir_mb = 256, cache_seats = 128, internal_reserve_seats = 100)
    closed = Mock()
    with ExitStack() as stack:
        stack.callback(closed)
        bound = viewer.assemble_seat_model(config, models, storage, stack)
    with closing(bound):
        closed.assert_not_called()
        assert bound.warmup_bots == [(3, 'B'), (4, 'A')]
        assert isinstance(bound.admission, SeatAdmission) and bound.admission.storage is storage
        assert bound.errors == SeatErrors(StaleRequest, UnknownSeat, (SeatConflict, MahjongInputError))
        pin = (ROOT / 'runtime.lock').read_text().strip()
        for origin, owner in storage.items():
            routes = bound.seats[origin]
            assert routes.storage is owner and routes.seats.keys() == models.keys()
            for route, seat in routes.seats.items():
                assert seat.model is models[route] and seat.storage is owner
                assert seat.identity == (route[0], pin)
    closed.assert_called_once_with()


class ProjectedEvents(EventCodec):
    """Choose a legal move from real native projections with no checkpoint."""

    layout = replace(EventCodec.layout, snapshot_bytes = MAX_SNAPSHOT_BYTES, action_bytes = MAX_ACTION_BYTES)

    def read(self, state, cache, prepared, *, ends_at = None):
        players = state.events[0]['num_players']
        projector = library().new_projector(players = players, seat = state.settings['seat'],
            east_only = state.settings['east'], bot = state.settings['bot'])
        try:
            frame = None
            for event in state.events:
                frame = projector.apply(event)
            choices = [] if frame is None else [action for _, action in frame.actions if action['type'] != 'reach_dahai']
            event = max(choices, key = rules_action) if choices else dict(type = 'none')
            return dict(event = table_reaction(event), native_action = int(rules_action(event)) if choices else None,
                        riichi_discard = None)
        finally:
            projector.close()


class ProjectedSeats(Seats):
    def __init__(self, storage, directory, models):
        self.directory = directory
        self.service = SeatService(ProjectedEvents(), storage = storage)
        self.seats = {(n, bot): SimpleNamespace(storage = storage, identity = None, model = SimpleNamespace(
            players = n, library = library(), layout = ProjectedEvents.layout)) for n, bot in models}


@pytest.mark.parametrize("players", [3, 4])
def test_remote_seat_projects_locally_and_keeps_the_chosen_remote_model(tmp_path, monkeypatch, players):
    from riichi_runtime.seats.storage import MemoryStorage
    from miai.riichi.action_examples import FIRST_DISCARD, sanma_opening
    from miai.riichi.local.bot_connection import Connections, Endpoint
    from miai.riichi.local.bots import BotSession, Recommendation
    from miai.riichi.local.opponents import Bindings, Opponent, TableOpponents
    from miai.riichi.seat_worker import VariantSeats
    from miai.server.database import Database

    events = sanma_opening() if players == 3 else FIRST_DISCARD
    seat, request = "a" * 32, "b" * 32
    endpoint = Endpoint("miai", "127.0.0.1", 1, "external")
    calls = []

    def decide(session, settings, history, delta, legal, *, role):
        calls.append((session.endpoint, settings["bot"], role))
        return Recommendation(next(move for move in legal if move["type"] == "dahai"), None, None)

    monkeypatch.setattr(BotSession, "decide", decide)
    storage = MemoryStorage()
    local = library()
    routes = {(n, bot): SimpleNamespace(storage = storage, identity = None, model = SimpleNamespace(
        players = n, library = local, layout = ProjectedEvents.layout))
        for n in (3, 4) for bot in reversed(local.bots(n))}
    with closing(Database(tmp_path / "opponents.sqlite")) as database:
        bindings = Bindings(database)
        bindings.assign(seat, Opponent(endpoint, dict(players = players)))
        opponents = TableOpponents(VariantSeats(routes, storage), bindings, Mock(), Connections(), local)
        for _ in range(2):
            opponents.start(seat, request, events, seat = 0, bot = endpoint.model, east = False, timelimit = None)
        assert calls == [(endpoint, endpoint.model, "play")]
        assert opponents.bots[seat].codec.model is routes[players, local.bots(players)[0]].model
        opponents.close(seat)
        assert not opponents.bots and not list(storage.list())


@pytest.fixture
def viewer_server(tmp_path, monkeypatch):
    from riichi_runtime.game.review import review, review_prepared

    hashes = {}
    owners = []

    def load_models(config, stack, *, with_outcome):
        assert with_outcome == "available"
        from miai.riichi.model_packages import bindings

        pair = {n: FixedReviewModel(n) for n in (3, 4)}
        models = {route: pair[route[0]] for route, _ in bindings(config)}
        for players, bot in models:
            hashes.setdefault(str(players), {})[bot] = str(players) * 64
        owners.append(models)
        stack.callback(owners.remove, models)
        return models

    def analysis(models, handles):
        assert models is owners[0]

        def forward(prepared, *, map_hands):
            model = models[prepared.players, prepared.bot]
            return review_prepared(prepared, model, map_hands = map_hands)
        def reviewer(game, seat, bot):
            return review(game, seat, models[len(game.names), bot], bot = bot)
        return ReviewModel(hashes, library(), reviewer, forward, simulation(), lambda: None, handles.pop_all().close)

    def seats(config, models, storage, resources):
        assert models is owners[0]
        size = seat_bytes(ProjectedEvents.layout)
        budget = seat_budget(config, {key: SimpleNamespace(seat_bytes = size) for key in models})
        assert budget['processes'] == 2 and budget['extra_calls'] == 0
        admission = SeatAdmission(storage, **budget, priority = CachePriority.RESERVED_SHARES,
                                  internal_reserve_seats = config['internal_reserve_seats'])
        return SimpleNamespace(admission = admission, hashes = hashes, errors = SeatErrors(StaleRequest, UnknownSeat, (SeatConflict,)),
            seats = {origin: ProjectedSeats(owner, tmp_path, models) for origin, owner in storage.items()},
            warm_up = lambda worker: None, close = lambda: None)

    def warm(service):
        service.deal = seeded_deal(1, 20261117)
        service.pace = QUICK

    monkeypatch.setattr(viewer, 'load_models', load_models)
    monkeypatch.setattr(viewer, 'assemble_review_model', analysis)
    monkeypatch.setattr(viewer, 'assemble_seat_model', seats)
    monkeypatch.setattr(TableService, 'warm_up', warm)
    rooms = iter(['OPENED', 'BRANCH', 'THIRDS'])
    monkeypatch.setattr('miai.riichi.tables.random_room_code', lambda: next(rooms))
    frontend = tmp_path / 'dist'
    (frontend / 'assets').mkdir(parents = True)
    icons = frontend / 'media' / 'riichi'
    icons.mkdir(parents = True)
    (icons / 'favicon.ico').write_bytes(b'local icon')
    (frontend / 'index.html').write_text('<html><head></head><body>constructed page</body></html>')
    sequence = count(1)

    @contextmanager
    def opened():
        sender = LocalSender(random_bytes = lambda size: next(sequence).to_bytes(size, 'big'))
        with viewer.application(packages.settings(tmp_path, tmp_path / 'models', '2612'), sender, frontend) as server:
            assert len(owners) == 1
            yield server, sender
            assert not server.app.state.reviews.publisher.readers
            assert len(owners) == 1
        assert not owners

    return opened


@pytest.fixture
def local_page(viewer_server):
    @contextmanager
    def opened():
        with viewer_server() as (server, sender):
            app = app_for_test(server)
            app.add_middleware(RequestLogMiddleware, service = 'riichi', sender = sender)
            with TestClient(app, headers = {"user-agent": "Mozilla/5.0 (X11; Linux x86_64)"}) as page:
                assert 'constructed page' in page.get('/play').text
                app.state.gateway.branch_deal = fixed_branch_deal
                yield page

    return opened


def test_desktop_workers_handle_exactly_the_declared_messages(local_page, monkeypatch):
    handled = set()
    start = Worker.start

    async def record_handlers(worker):
        await start(worker)
        for handlers in worker.handlers.values():
            handled.update(handlers)

    monkeypatch.setattr(Worker, 'start', record_handlers)
    with local_page():
        assert handled == set(RIICHI.schemas.table)


def test_desktop_contract(local_page):
    assert CONTRACT_OWNERS == GAMES == ('riichi',)
    with local_page() as page:
        apps = {'riichi': page.app}
        contract = derive_contract(game = 'riichi', error_codes = PLAYER_ERROR_CODES, apps = apps.values(),
                                   adapter = TableGatewayAdapter, constants = CONSTANTS)
        routes = route_servers(apps)
    assert {'/api/local/rooms', '/api/local/reviews', '/api/local/edits/review'} <= routes.keys()
    assert not {'/api/stats', '/api/tenhou/dispatches', '/api/health/report', '/api/evaluations/{name}'} & routes.keys()
    for name, schema in shared_contract()['schemas'].items():
        assert contract['schemas'][name] == schema, name
    path = contract_path('riichi')
    files = {
        path: contract_text(contract),
        servers_path('riichi'): contract_text(routes),
        path.parent / 'frontend/src/generated/contract.ts': render_game(contract),
    }
    for file, text in files.items():
        if os.environ.get('MIAI_UPDATE_CONTRACTS') == '1':
            file.write_text(text, encoding = 'utf-8')
        assert file.read_text(encoding = 'utf-8') == text, file


def test_desktop_owner_receives_the_local_viewer_only_after_listening(viewer_server, monkeypatch):
    together = Barrier(2, timeout = 5)
    warmed = []
    assemble = viewer.assemble_review_model

    def checked(models, handles):
        analysis = assemble(models, handles)

        def reviewer(hand, seat, bot):
            together.wait()
            result = analysis.reviewer(hand, seat, bot)
            warmed.append(len(hand.names))
            return result

        return replace(analysis, reviewer = reviewer)

    monkeypatch.setattr(viewer, 'assemble_review_model', checked)

    async def run():
        owner, child = socket.socketpair()
        with owner, child, viewer_server() as (game, _):
            pipes = child.fileno(), child.fileno()
            server = desktop_server(game, pipes, 0)
            with bound_socket(pipes, 0) as listener:
                async with asyncio.TaskGroup() as group:
                    group.create_task(server.serve(sockets = [listener]))
                    reader, writer = await asyncio.open_connection(sock = owner)
                    try:
                        port = int.from_bytes(await reader.readexactly(2), 'big')
                        assert await reader.readexactly(1) == b'R'
                        assert sorted(warmed) == [3, 4]
                        response, request = await asyncio.open_connection('127.0.0.1', port)
                        request.write(b'GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n')
                        await request.drain()
                        reply = await response.read()
                        request.close()
                        await request.wait_closed()
                        assert reply.startswith(b'HTTP/1.1 200') and b'constructed page' in reply
                    finally:
                        writer.close()
                        await writer.wait_closed()
            assert server.should_exit
    asyncio.run(run())


def test_desktop_exit_interrupts_catalog_before_http_drain(viewer_server, tmp_path):
    seen = Event()
    release = Event()

    def peer(ws):
        assert receive(ws) == HELLO
        seen.set()
        release.wait(8)

    async def run(bot):
        owner, child = socket.socketpair()
        with owner, child, viewer_server() as (game, _):
            pipes = child.fileno(), child.fileno()
            server = desktop_server(game, pipes, 0)
            with bound_socket(pipes, 0) as listener:
                serving = asyncio.create_task(server.serve(sockets = [listener]))
                reader, writer = await asyncio.open_connection(sock = owner)
                port = int.from_bytes(await reader.readexactly(2), 'big')
                assert await reader.readexactly(1) == b'R'
                slot = dict(protocol = 'miai', model = 'test', host = '127.0.0.1', port = bot)
                revision = save_models(tmp_path, 4, [entry(slot, ['play'])])
                body = dict(revision = revision, index = 0, request = dict(
                    mode = '1h-3b', east = False, single = True, style = 'custom', display_name = 'P'))
                async with httpx.AsyncClient(trust_env = False) as client:
                    call = asyncio.create_task(client.post(f'http://127.0.0.1:{port}/api/local/rooms', json = body))
                    try:
                        assert await asyncio.to_thread(seen.wait, 3)
                        writer.close()
                        await writer.wait_closed()
                        call.cancel()
                        await asyncio.gather(call, return_exceptions = True)
                        await asyncio.wait([serving], timeout = 3)
                        assert serving.done()
                    finally:
                        writer.close()
                        release.set()
                        await serving

    with listening(peer) as bot:
        asyncio.run(run(bot))


def receipt_result(page, response):
    assert response.status_code == 202, response.text
    return read_receipt(page, response.json()['receipt'])


def read_receipt(page, token):
    deadline = time.monotonic() + 5
    while True:
        result = page.get('/api/commands', headers = {'X-Miai-Receipt': token})
        if result.status_code != 202:
            assert result.status_code == 200, result.text
            return result.json()
        assert time.monotonic() < deadline
        time.sleep(.01)


def test_viewer_serves_editor_receipt_through_local_workers_after_restart(local_page, tmp_path):
    check = dict(seat = 0, east = True, events = position())
    with local_page() as page:
        response = page.post('/api/edits/check', json = check)
        assert receipt_result(page, response) == dict(conflict = None)
    # A second command was accepted by an earlier desktop but had no result at shutdown.
    path = tmp_path / 'library' / 'riichi.sqlite'
    request = '1800000000.123-' + 'b' * 32
    metadata = dict(request_id = request, enqueued_at_us = 1800000000123000, kind = 'edit.check', schema = 1)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('INSERT INTO command_receipts VALUES (?, ?)', (digest('pending'), 'check:' + request))
        db.execute("""INSERT INTO local_deliveries (queue, message_id, headers, body, priority, deliveries)
            VALUES ('riichi.prepare.interactive.v5', ?, ?, ?, 0, 1)""",
            ('check:' + request, json.dumps(metadata), json.dumps(check).encode()))
    with local_page() as page:
        assert receipt_result(page, response) == dict(conflict = None)
        assert read_receipt(page, 'pending') == dict(conflict = None)
    with closing(sqlite3.connect(path)) as db:
        assert not db.execute('SELECT 1 FROM local_deliveries WHERE message_id = ?', ('check:' + request,)).fetchone()
    assert list((tmp_path / 'logs' / 'requests').glob('*/*.jsonl'))


def finished_review(page, asked):
    assert asked.status_code == 200, asked.text
    route = f"/api/reviews/{asked.json()['id']}"
    deadline = time.monotonic() + 7
    while (result := page.get(route).json())['status'] != 'done':
        assert result['status'] in ('queued', 'running') and time.monotonic() < deadline, result
        time.sleep(.01)
    return route, result['review']


@pytest.mark.parametrize('stage, fail', [('prepare', False), ('review', False), ('review', True)])
def test_desktop_watchdog_keeps_the_review_and_its_service_alive(local_page, monkeypatch, tmp_path, stage, fail):
    reported, resume = Event(), Event()
    owner, method = (viewer.DesktopPrepare, 'run') if stage == 'prepare' else (viewer.DesktopHandlers, 'review')
    run, record = getattr(owner, method), JobEvents.record

    def observe(events, **fields):
        record(events, **fields)
        if fields['event'] == 'watchdog':
            reported.set()

    def slow(handler, message, id):
        if not resume.is_set():
            # Advance only this delivery's clock, inside its real worker thread.
            compute = current.get()
            compute.clock = lambda: compute.began + 600.
            assert resume.wait(5)
            if fail:
                raise ValueError('review failed after the deadline')
        return run(handler, message, id)

    monkeypatch.setattr(JobEvents, 'record', observe)
    monkeypatch.setattr(owner, method, slow)
    log = json.loads(SAMPLES[1].read_bytes())
    log['log'] = log['log'][:1]
    with local_page() as page:
        asked = page.post('/api/reviews', json = dict(log = log, seat = 0, mode = 'balanced'))
        job = asked.json()['id']
        try:
            assert reported.wait(3)
            assert page.get('/api/bot').status_code == 200
            assert page.get('/api/reviews/' + job).json()['status'] in ('queued', 'running')
            row = page.app.state.reviews.jobs.get(job)
            assert row['stage_failures'] == 0
        finally:
            resume.set()
        if not fail:
            finished_review(page, asked)
        _, second = finished_review(page, page.post('/api/reviews', json = dict(log = log, seat = 0, mode = 'first')))
        assert second['mode'] == 'first'
        if fail:
            assert page.get('/api/reviews/' + job).json()['status'] == 'failed'
    events = [json.loads(line) for path in (tmp_path / 'logs/requests').glob('*/job.jsonl')
              for line in path.read_text().splitlines()]
    alerts = [e for e in events if e['event'] == 'watchdog']
    assert [(e['job_id'], e['stage'], e['compute_s']) for e in alerts] == [(job, stage, 600.)]
    assert not any(e['event'] == 'redelivered' for e in events)
    with local_page() as page:
        assert page.get('/api/reviews/' + job).json()['status'] == ('failed' if fail else 'done')


@pytest.mark.parametrize('players', [3, 4])
def test_offline_table_hand_and_review(local_page, players, tmp_path):
    with local_page() as page:
        assert page.get('/api/bot').json() == dict(backend = 'mikiri', version = '2612')
        revision = save_models(tmp_path, players, [entry(dict(protocol = 'integrated'), ['play', 'review'], 'balanced')])
        opened = receipt_result(page, page.post('/api/local/rooms', json = dict(
            revision = revision, index = 0, request = dict(
                mode = f'1h-{players - 1}b', east = False, single = True, style = 'balanced', display_name = 'P'))))
        room = f"/rooms/{opened['room_id']}"
        token = opened['your_token']
        # The dealer has already acted. A restart drops every bot's MemoryStorage.
        with page.websocket_connect('/ws' + room) as connection:
            connection.send_json(dict(type = 'hello', player_token = token, protocol = identity_for('riichi')))
            decision = connection.receive_json()
            while not decision['view']['options']:
                decision = connection.receive_json()
            assert decision['view']['turn'] > 0
    with local_page() as page:
        steps = play_the_hand(page, opened['room_id'], token)
        assert steps[0]['view']['turn'] == decision['view']['turn']
        assert steps[0]['view']['options'] == decision['view']['options']
        assert steps[-1]['view']['over']
        assert receipt_result(page, page.post('/api' + room + '/leave', json = dict(player_token = token))) == {'state': 'over'}
        log = sanma_record() if players == 3 else json.loads(SAMPLES[1].read_text())
        log['log'] = log['log'][:1]
        asked = page.post('/api/reviews', json = dict(log = log, seat = 0, mode = 'balanced'))
        route, reviewed = finished_review(page, asked)
        assert len(reviewed['names']) == players
        record = page.get(route.replace('/api/reviews/', '/api/review-logs/')).json()
        assert set(record) == {'log', 'seat', 'mode'}
        assert record['seat'] == 0 and record['mode'] == 'balanced'
        from riichi_runtime.game.tenhou6 import read_tenhou6
        assert read_tenhou6(record['log']).events == reviewed['events']
        assert [hand[-1] for hand in record['log']['log']] == reviewed['results']
        _, comparison = finished_review(page, page.post('/api/reviews', json = dict(record, mode = 'first')))
        assert comparison['mode'] == 'first'
        for field in ('seat', 'east', 'events', 'results'):
            assert comparison[field] == reviewed[field]
        branch = dict(at = reviewed['decisions'][0]['at'] + 1, belief = 'recorded-wall')
        _, simulated = finished_review(page, page.post(route + '/simulate', json = branch))
        assert len(simulated['names']) == players
        taken = receipt_result(page, page.post(route + '/take-over', json = branch))
        assert taken['room_id'] == 'BRANCH'
        closed = page.post('/api/rooms/BRANCH/leave', json = dict(player_token = taken['your_token']))
        assert receipt_result(page, closed) == dict(state = 'closed')
    with local_page() as page:
        assert page.get(route).json()['review'] == reviewed
        assert list((tmp_path / 'library' / 'reviews').glob('*.json.gz'))


def test_local_admission_counts_pending_and_stored_seats_once(monkeypatch):
    conn = object()
    committed = {conn: {"closing", "in-play"}}
    monkeypatch.setattr(viewer, "committed_table_ids_in", lambda current: committed[current].copy())
    catalog = [SimpleNamespace(seat_id = key) for key in ("in-play", "stored")]
    seats = viewer.LocalSeats(capacity = 6, storage = {"internal": SimpleNamespace(list = lambda: catalog)})
    seats.check("table", 4, tables = 2)
    seats.admit_in(conn, "table", 3)
    with pytest.raises(PlayerError) as full:
        seats.admit_in(conn, "table", 4)
    assert full.value.code == "tables_full" and seats.refused == 1
    catalog.pop()
    seats.admit_in(conn, "table", 4)


def test_viewer_reports_only_its_configured_home_services(local_page):
    with local_page() as page:
        for route in ('/stats', '/api/stats', '/debug', '/health', '/internal/health', '/api/tenhou/dispatches'):
            assert page.get(route).status_code == 404
        assert not hasattr(page.app.state.backend, "pools")
        seats = page.app.state.tables.seats
        assert not hasattr(seats, "dispatches")
        with page.app.state.backend.jobs.database.write_transaction() as conn:
            seats.admit_in(conn, "table", 3)
            assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='tenhou_dispatches'").fetchall()
        fetch = page.app.state.backend.jobs.pool_descriptor('fetch')['state']['fetch']
        assert set(fetch) == {'read', 'refused', 'health', 'slots'}
        assert set(fetch['health']) == {'tenhou'}
        assert page.get('/media/riichi/favicon.ico').content == b'local icon'
        for url in ('/', '/play', '/settings'):
            assert 'constructed page' in page.get(url).text
        assert page.get('/api/human-check').json() == dict(
            site_key = None, majsoul_links = True, tenhou_dispatch = False, health = False)


def test_reopening_the_viewer_resumes_only_the_same_share_without_another_submission(local_page, tmp_path, monkeypatch):
    log = json.loads(SAMPLES[0].read_text())
    link = 'https://game.maj-soul.com/1/?paipu=fixture'
    share = link + '_a1_2'
    pasted = '雀魂牌谱 game.maj-soul.net/2/#?paipu=fixture_a1_2&from=unrelated'
    calls = []
    challenge = Mock()
    challenge.Challenge.from_dict.side_effect = [
        SimpleNamespace(parameters = SimpleNamespace(data = dict(receipt = token), expires_at = 500)) for token in ('first', 'second')]
    challenge.Payload.return_value.to_base64.return_value = 'test-proof'
    monkeypatch.setattr(majsoul, 'altcha', challenge)
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 41.])))

    def site(request):
        body = json.loads(request.content) if request.method == 'POST' else {}
        calls.append((request.url.path, body.get('link'), request.headers.get('x-miai-receipt')))
        if request.url.path == '/api/logs/challenge':
            return httpx.Response(200, json = {})
        if request.url.path == '/api/logs':
            if body['link'] == share:
                raise httpx.ReadError('first acknowledgement lost')
            return httpx.Response(202, json = dict(receipt = 'second'))
        if len(calls) <= 4:
            raise httpx.ReadTimeout('offline')
        return httpx.Response(200, json = dict(log = log, seat = 0 if request.headers['x-miai-receipt'] == 'first' else None))

    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
    with local_page() as page:
        assert page.post('/api/logs', json = dict(link = pasted)).status_code == 503
    with local_page() as page:
        assert len(calls) == 4  # Opening a viewer does not contact the site.
        for url, seat in ((link, None), (share + '&more=x#ignored', 0)):
            answer = page.post('/api/logs', json = dict(link = url))
            assert answer.json() == dict(log = log, seat = seat)
            delivery = answer.headers[majsoul.DELIVERY]
            assert page.post('/desktop/received', headers = {majsoul.DELIVERY: delivery}).status_code == 204
        assert page.app.state.gateway.origins.of(log) == MAJSOUL
    assert [call[1] for call in calls if call[1] is not None] == [share, share, link, link]
    assert [call[2] for call in calls if call[0] == '/api/commands'] == ['first', 'first', 'second', 'first']
    assert len(list((tmp_path / 'library' / 'games').glob('*.json'))) == 1


def test_mahjong_soul_links_share_a_local_game_but_keep_their_own_seat(local_page, tmp_path, monkeypatch):
    log = json.loads(SAMPLES[0].read_text())
    answers = [dict(log = log, seat = seat) for seat in (0, None)]
    saved_read = majsoul.PendingRead('saved', 500)
    read = AsyncMock(side_effect = [PlayerError('log_fetch_busy', 'Try again.'),
                                    *((saved_read, httpx.Response(200, json = answer)) for answer in answers)])
    monkeypatch.setattr(majsoul, 'begin', read)
    link = 'https://game.maj-soul.com/1/?paipu=fixture'
    games = tmp_path / 'library' / 'games'
    with local_page() as page:
        busy = page.post('/api/logs', json = dict(link = link))
        assert busy.status_code == 503 and busy.json()['detail']['code'] == 'log_fetch_busy'
        assert busy.headers['Retry-After'] == '5' and not list(games.glob('*.json'))
        for text, expected in zip(('雀魂牌谱 ' + link + '_a1', link), answers, strict = True):
            result = page.post('/api/logs', json = dict(link = text))
            assert result.status_code == 200 and result.json() == expected
        assert [call.args[2] for call in read.await_args_list] == [link, link + '_a1', link]
        assert page.app.state.gateway.origins.of(log) == MAJSOUL
    saved = games / f'{game_id(log)}.json'
    assert list(games.glob('*.json')) == [saved]
    assert json.loads(saved.read_bytes()) == log
    assert library_entry(saved, library())['names'] == log['name'][:3]
    diagnostics = tmp_path / 'logs' / 'requests'
    assert not (diagnostics / 'blobs').exists()
    records = [json.loads(line) for path in diagnostics.glob('*/*.jsonl') for line in path.read_bytes().splitlines()]
    links = [row for row in records if row.get('route') == '/api/logs']
    assert [row['status'] for row in links] == [503, 200, 200]
    assert all('request' not in row and 'response' not in row for row in links)
    assert link not in json.dumps(records)
    assert not list((tmp_path / 'library' / 'reviews').glob('*.json.gz'))


def test_tenhou_links_still_read_the_local_cache_without_the_site(local_page, monkeypatch):
    read = AsyncMock()
    monkeypatch.setattr(majsoul, 'read_link', read)
    log_id = '2026010112gm-0001-0000-00000001'
    fetched = []

    def fetch(link, *, opener):
        import urllib.request
        assert not any(isinstance(handler, urllib.request.ProxyHandler) for handler in opener.handlers)
        fetched.append(link.log_id)
        return b'local mjlog'

    monkeypatch.setattr(viewer, 'fetch_mjlog', fetch)
    monkeypatch.setattr('miai.riichi.worker.records.read_mjlog', lambda record, id: json.loads(SAMPLES[1].read_text()))
    with local_page() as page:
        for text, seat in ((f'https://tenhou.net/0/?log={log_id}&tw=2', 2), (log_id, None)):
            result = receipt_result(page, page.post('/api/logs', json = dict(link = text)))
            assert result['seat'] == seat
        assert fetched == [log_id]
        read.assert_not_awaited()


def test_local_collector_expires_idle_memory_and_retains_recent_seats(local_page, monkeypatch):
    from riichi_runtime.seats import storage
    from threading import Event

    expired, cached, recent = ('1' * 32, '2' * 32, '3' * 32)
    owners = []
    original = storage.MemoryStorage

    def create():
        owner = original()
        for seat, idle in ((expired, IDLE_SECONDS), (cached, CACHE_IDLE_SECONDS), (recent, 0)):
            with owner.start(seat, layout = EventCodec.layout) as record:
                record.last_used -= idle
                with record.cache(layout = EventCodec.layout) as cache:
                    cache.clear()
        owners.append(owner)
        return owner

    collected = Event()
    results = {}
    collect = viewer.collect_seats

    def record(storages, database, room_seats):
        results.update(collect(storages, database, room_seats))
        collected.set()

    monkeypatch.setattr(storage, 'MemoryStorage', create)
    monkeypatch.setattr(viewer, 'collect_seats', record)
    monkeypatch.setattr(viewer, 'GC_SECONDS', .01)
    with local_page():
        assert collected.wait(2)
        assert len(owners) == len(ORIGINS)
        for owner in owners:
            assert {seat.seat_id: seat.cached for seat in owner.list()} == {cached: False, recent: True}


@pytest.mark.parametrize("phase", ["seats", "opponents"])
def test_shutdown_joins_the_active_seat_sweep_before_releasing_its_owners(viewer_server, monkeypatch, phase):
    from threading import Event

    entered, release = Event(), Event()
    stopping = asyncio.Event()
    events = []
    stop = viewer.Connections.stop
    shutdown = viewer.TableOpponents.shutdown

    def block(*args):
        entered.set()
        assert release.wait(5)
        events.append("collected")

    def disconnect(connections):
        stop(connections)
        stopping.set()

    class Database(viewer.Database):
        def close(self):
            events.append("database closed")
            super().close()

    def close_opponents(opponents):
        events.append("opponents closed")
        shutdown(opponents)

    monkeypatch.setattr(viewer, "GC_SECONDS", 0)
    monkeypatch.setattr(viewer, "Database", Database)
    monkeypatch.setattr(viewer.Connections, "stop", disconnect)
    monkeypatch.setattr(viewer.TableOpponents, "shutdown", close_opponents)
    if phase == "seats":
        monkeypatch.setattr(viewer, "collect_seats", block)
    else:
        monkeypatch.setattr(viewer.TableOpponents, "collect", block)

    async def run(server):
        async def serve():
            async with server.started():
                assert await asyncio.to_thread(entered.wait, 2)

        task = asyncio.create_task(serve())
        try:
            await asyncio.wait_for(stopping.wait(), 5)
        finally:
            release.set()
            await task

    with viewer_server() as (server, _):
        asyncio.run(run(server))
    assert events == ["collected", "database closed", "opponents closed"]


def test_local_model_pair_released_on_seat_binding_failure(viewer_server, monkeypatch):
    events = []

    def load(config, handles, *, with_outcome):
        for players in (3, 4):
            handles.callback(events.append, players)
        return {3: object(), 4: object()}

    def bind(models, handles):
        return SimpleNamespace(close = handles.pop_all().close)

    def fail(config, models, storage, resources):
        raise RuntimeError('seat setup failed')

    monkeypatch.setattr(viewer, 'load_models', load)
    monkeypatch.setattr(viewer, 'assemble_review_model', bind)
    monkeypatch.setattr(viewer, 'assemble_seat_model', fail)
    with pytest.raises(RuntimeError, match = 'seat setup failed'), viewer_server():
        pytest.fail('Startup should have failed')
    assert events == [4, 3]


def save_models(directory, players, items):
    path = directory / 'comparisons.json'
    path.write_text(json.dumps({3: [], 4: [], players: items}))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry(slot, roles, mode = 'custom'):
    return dict(label = 'Test', slot = slot, mode = mode, roles = roles)


@pytest.mark.parametrize('kind', ['review', 'edit', 'simulation'])
def test_selected_reviewer_commits_only_with_the_job(local_page, monkeypatch, kind):
    from miai.riichi.local.opponents import Bindings, LocalBot
    from miai.server.broker.limits import QueueFull

    with local_page() as page:
        reviews = page.app.state.reviews
        engines = reviews.engines
        if kind == 'edit':
            route = '/api/local/edits/review'
            events = position()
            players = len(events[1]['scores'])
            request = dict(names = ['P'] * players, seat = 0, east = True, mode = 'custom', events = events, focus = 0)
        else:
            route = '/api/local/reviews'
            log = json.loads(SAMPLES[1].read_text())
            log['log'] = log['log'][:1]
            players = len(log['name'])
            request = dict(log = log, seat = 0, mode = 'custom')
        item = entry(dict(protocol = 'mikiri', model = 'B'), ['review'])
        revision = save_models(engines.choices.parent, players, [item])
        body = dict(request = request, index = 0, revision = revision)
        if kind == 'simulation':
            route, reviewed = finished_review(page, page.post(route, json = body))
            route += '/simulate'
            body = dict(at = reviewed['decisions'][0]['at'] + 1, belief = 'recorded-wall')
        staged = []
        assign = Bindings.assign_in

        def interrupt(conn, key, engine):
            staged.append(key.removeprefix('review/'))
            assign(conn, key, engine)
            assert conn.execute('SELECT 1 FROM jobs WHERE id = ?', (staged[0],)).fetchone()
            raise QueueFull('review', 1)

        with monkeypatch.context() as fault:
            fault.setattr(Bindings, 'assign_in', staticmethod(interrupt))
            rejected = page.post(route, json = body)
        assert rejected.json()['detail']['code'] == 'review_queue_full'
        job, = staged
        assert engines.engine(job) is None and reviews.jobs.get(job) is None
        assert not reviews.inputs.path(job).exists()
        committed = Mock(wraps = assign)
        monkeypatch.setattr(Bindings, 'assign_in', staticmethod(committed))
        accepted = page.post(route, json = body)
        assert accepted.status_code == 200 and accepted.json()['id'] == job
        assert engines.engine(job) == LocalBot('B')
        finished_review(page, accepted)
        committed.assert_called_once()
    with local_page() as page:
        assert page.app.state.reviews.engines.engine(job) == LocalBot('B')


@pytest.mark.parametrize('players', [3, 4])
def test_external_table_uses_local_rules_for_each_seat(local_page, players, tmp_path):
    profile = dict(PROFILE, players = players, policy = 'choice')
    streams = []
    closed = Barrier(players, timeout = 4)

    def peer(ws):
        stream = []
        streams.append(stream)
        choice_engine(ws, profile, stream.extend, disconnect = False)
        if stream:
            closed.wait()

    with listening(peer) as port, local_page() as page:
        slot = dict(protocol = 'miai', model = 'test', host = '127.0.0.1', port = port)
        revision = save_models(tmp_path, players, [entry(slot, ['play'])])
        opened = receipt_result(page, page.post('/api/local/rooms', json = dict(
            revision = revision, index = 0, request = dict(
                mode = f'1h-{players - 1}b', east = False, single = True, style = 'custom', display_name = 'P'))))
        steps = play_the_hand(page, opened['room_id'], opened['your_token'])
        assert steps[-1]['view']['over']
        closed.wait()
        assert sum(bool(stream) for stream in streams) == players - 1
    assert not list((tmp_path / 'logs' / 'faults').rglob('*.json'))


def test_edited_review_keeps_its_own_source(local_page):
    with local_page() as page:
        log = json.loads(SAMPLES[1].read_bytes())
        log['log'] = log['log'][:1]
        sources = []
        for mode in ('balanced', 'first'):
            route, record = finished_review(page, page.post('/api/reviews', json = dict(log = log, seat = 0, mode = mode)))
            sources.append(route.rsplit('/', 1)[-1])
        from riichi_runtime.game.mjai_events import private

        events = [private(e, 0) for e in record['events'][:3]]
        drawn = events[-1]['pai']
        events[-1].update(tehai_seat = 0, tehai_drawn = drawn, tehai = [*events[1]['tehais'][0], drawn])
        routes = {}
        for source, focus in [(sources[0], 2), (sources[1], 2), (None, 2), (None, 1), (sources[0], 2)]:
            body = dict(events = events, source = source, seat = 0, east = record['east'],
                        names = list('ABCD'), mode = 'balanced', focus = focus, results = [])
            route, result = finished_review(page, page.post('/api/edits/review', json = body))
            assert result['edited']['review'] == source
            assert result['edited']['focus'] == focus
            assert routes.setdefault((source, focus), route) == route
        assert len(set(routes.values())) == 4
    with local_page() as page:
        for (source, focus), route in routes.items():
            origin = page.get(route).json()['review']['edited']
            assert (origin['review'], origin['focus']) == (source, focus)


@pytest.mark.parametrize('library_first', [True, False])
def test_table_and_import_keep_their_own_bot_seats(local_page, tmp_path, library_first):
    with local_page() as page:
        revision = save_models(tmp_path, 4, [entry(dict(protocol = 'integrated'), ['play', 'review'], 'balanced')])
        opened = receipt_result(page, page.post('/api/local/rooms', json = dict(
            revision = revision, index = 0, request = dict(
                mode = '1h-3b', east = False, single = True, style = 'balanced', display_name = 'P'))))
        code, token = opened['room_id'], opened['your_token']
        assert play_the_hand(page, code, token)[-1]['view']['over']
        header = page.app.state.tables.store.get(code).header
        log = json.loads((tmp_path / 'library' / 'games' / (header['log_id'] + '.json')).read_bytes())
        original = header['review_input']
        request = dict(log = log, seat = original['seat'], mode = original['mode'])
        submissions = [
            ('/api/local/reviews', dict(revision = revision, index = 0, request = request), []),
            (f'/api/rooms/{code}/review', dict(player_token = token), original['miai_seats']),
        ]
        assert len(original['miai_seats']) == 3
        routes = set()
        for path, body, seats in submissions if library_first else reversed(submissions):
            route, result = finished_review(page, page.post(path, json = body))
            assert result['miai_seats'] == seats
            routes.add(route)
        assert len(routes) == 2


@pytest.mark.parametrize('destination', [viewer.MAIN, viewer.EDIT])
def test_desktop_progress_counts_only_jobs_for_the_same_reader(local_page, destination):
    from miai.riichi.local.bot_connection import Endpoint
    from miai.riichi.local.opponents import LocalBot, Opponent
    from miai.riichi.messages import Kind
    from miai.riichi.prepare_inputs import GENERAL, INTERACTIVE

    remote = Opponent(Endpoint('miai', '127.0.0.1', 1, 'test'), PROFILE)
    queue, source = (GENERAL, 'pasted') if destination == viewer.MAIN else (INTERACTIVE, 'edited')
    with local_page() as page:
        reviews = page.app.state.reviews
        # Leave the jobs in preparation without publishing them so the same backlog is visible to every read.
        with reviews.jobs.database.write_transaction() as conn:
            for at, (key, engine, seconds) in enumerate([
                ('a', remote, 20.), ('b', None, 5.), ('c', remote, 3.), ('d', LocalBot('B'), 2.),
            ], 1):
                job = key * 20
                assert reviews.jobs.admit_in(conn, job, queue, Kind.PREPARE, accepted_at = at,
                    final_destination = destination, capacity = 8, mode = 'balanced' if engine is None else 'custom',
                    source = source, client = None, seat = 0, events = None, expected_seconds = seconds)
                if engine is not None:
                    viewer.Bindings.assign_in(conn, 'review/' + job, engine)
        for key, ahead, remaining in [('b', 0, 0.), ('c', 1, 20.), ('d', 1, 5.)]:
            progress = reviews.progress(key * 20, now = 10.)
            assert (progress['ahead'], progress['estimate'] - progress['elapsed']) == (ahead, remaining)


@pytest.mark.parametrize('editor', [False, True])
def test_local_review_finishes_while_external_bot_is_waiting(local_page, tmp_path, editor):
    waiting, resume = Event(), Event()
    profile = dict(PROFILE, players = 4, roles = ['review'], policy = 'choice')

    observations = []

    def observe(events):
        observations.extend(events)
        waiting.set()
        assert resume.wait(12)

    def peer(ws):
        choice_engine(ws, profile, observe, disconnect = False)

    with listening(peer) as port, local_page() as page:
        slot = dict(protocol = 'miai', model = 'test', host = '127.0.0.1', port = port)
        revision = save_models(tmp_path, 4, [entry(slot, ['review'])])
        if editor:
            path = '/edits/review'
            body = dict(seat = 0, events = position(), east = True, source = None, names = list('ABCD'), focus = 2, results = [])
        else:
            path = '/reviews'
            log = json.loads(SAMPLES[1].read_bytes())
            log['log'] = log['log'][:1]
            body = dict(seat = 0, log = log)
        remote = page.post('/api/local' + path, json = dict(revision = revision, index = 0, request = dict(body, mode = 'custom')))
        try:
            assert waiting.wait(3), remote.text
            _, local = finished_review(page, page.post('/api' + path, json = dict(body, mode = 'balanced')))
            assert local['mode'] == 'balanced'
        finally:
            resume.set()
        _, external = finished_review(page, remote)
        assert external['decisions']
        for decision in external['decisions']:
            assert sum(o['p'] for o in decision['options']) == 1 and decision['options'][0]['p'] == 1
        for event in observations:
            if event['type'] == 'start_kyoku':
                assert all(set(hand) == {'?'} for hand in event['tehais'][1:])
            if event['type'] == 'tsumo' and event['actor'] != 0:
                assert event['pai'] == '?'
