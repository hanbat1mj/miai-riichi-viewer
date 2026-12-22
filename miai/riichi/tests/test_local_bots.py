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
"""Wire-level checks against deterministic third-party programs with no model weights."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import socket
import subprocess
import sys
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from websockets.sync.client import ClientConnection
from websockets.sync.server import serve

from miai.riichi.local.bot_connection import BotError, Connections, Endpoint, HELLO, discover, exchange
from miai.riichi.local.bots import BotSession
from miai.riichi.local.opponents import selected_opponent
from miai.server.broker.schemas import PROBE
from miai.server.broker.watchdog import Watchdog


@contextmanager
def listening(handler):
    with serve(handler, '127.0.0.1', 0) as server:
        thread = Thread(target = server.serve_forever)
        thread.start()
        try:
            yield server.socket.getsockname()[1]
        finally:
            server.shutdown()
            thread.join()


def receive(ws):
    return json.loads(ws.recv())


def send(ws, reply):
    ws.send(json.dumps(reply))


SETTINGS = dict(seat = 1, east = False)
PASS = dict(type = 'none')
DRAW = dict(type = 'tsumo', actor = 1, pai = 'N')
DISCARD = dict(type = 'dahai', actor = 1, pai = 'N', tsumogiri = True)


def session_id():
    return 'a' * 32


PROFILE = dict(model = 'test', revision = 'one', players = 3, roles = ['play'], policy = 'full',
               analysis = [], ahead = False)


@pytest.mark.parametrize('change', ['valid', 'revision', 'seq', 'chosen', 'mass', 'session'])
def test_extended_negotiation_and_policy(change):
    request = []

    def opponent(ws):
        assert ws.request.path == '/miai'
        assert receive(ws) == HELLO
        profile = dict(PROFILE, revision = 'two') if change == 'revision' else PROFILE
        send(ws, dict(HELLO, type = 'catalog', profiles = [profile]))
        for raw in ws:
            message = json.loads(raw)
            request.append(message)
            if message['type'] == 'open':
                send(ws, dict(type = 'ready', session = session_id(), profile = PROFILE))
            elif message['type'] == 'decide':
                p = [.6, .2] if change == 'mass' else [.6, .4]
                send(ws, dict(type = 'decision', chosen = 2 if change == 'chosen' else 1,
                              seq = 2 if change == 'seq' else 1, analysis = [], policy = dict(kind = 'full', p = p),
                              session = 'other' if change == 'session' else session_id()))
            else:
                send(ws, dict(type = 'closed', session = session_id()))

    with listening(opponent) as port:
        session = BotSession(Endpoint('miai', '127.0.0.1', port, 'test'), PROFILE, session_id, Connections())
        legal = [DISCARD, dict(type = 'kita', actor = 1, pai = 'N')]
        if change == 'valid':
            reply = session.decide(SETTINGS, [DRAW], [DRAW], legal, role = 'play')
            assert reply.probabilities == (.6, .4) and reply.event == legal[1]
            session.close(completed = True)
            assert request[0] == dict(type = 'open', session = session_id(), profile = PROFILE,
                role = 'play', start = dict(type = 'start_game', num_players = 3, aka_flag = True, id = 1), east_only = False)
            assert request[1]['events'] == [DRAW] and request[1]['legal'] == legal
            assert request[2] == dict(type = 'close', session = session_id())
        else:
            with pytest.raises(BotError):
                session.decide(SETTINGS, [DRAW], [DRAW], legal, role = 'play')
            if change == 'revision':
                assert request == []


def test_viewer_exit_interrupts_a_bot_which_never_replies():
    reading = Event()

    def opponent(ws):
        receive(ws)
        reading.set()
        ws.wait_closed()

    connections = Connections()
    with listening(opponent) as port, ThreadPoolExecutor(1) as pool:
        session = BotSession(Endpoint('miai', '127.0.0.1', port, 'test'), PROFILE, session_id, connections)
        pending = pool.submit(session.decide, SETTINGS, [DRAW], [DRAW], [DISCARD], role = 'play')
        try:
            assert reading.wait(2)
        finally:
            connections.stop()
        with pytest.raises(BotError):
            pending.result(timeout = 2)
        assert not connections.active


def test_unavailable_profile_cannot_replace_a_selected_engine():
    def opponent(ws):
        assert receive(ws) == HELLO
        send(ws, dict(HELLO, type = 'catalog', profiles = [PROFILE]))

    with listening(opponent) as port:
        slot = dict(protocol = 'miai', host = '127.0.0.1', model = 'test', port = port)
        assert selected_opponent(dict(protocol = 'integrated'), 3, Connections(), 'play') is None
        with pytest.raises(BotError):
            selected_opponent(slot, 4, Connections(), 'play')
        with pytest.raises(BotError):
            selected_opponent(slot, 3, Connections(), 'review')


def choice_engine(ws, profile, observe, *, disconnect):
    assert receive(ws) == HELLO
    send(ws, dict(HELLO, type = 'catalog', profiles = [profile]))
    for message in map(json.loads, ws):
        if message['type'] == 'open':
            send(ws, dict(type = 'ready', session = message['session'], profile = profile))
        elif message['type'] == 'decide':
            if disconnect and message['seq'] > 1:
                ws.close()
                return
            observe(message['events'])
            send(ws, dict(type = 'decision', chosen = 0, seq = message['seq'], session = message['session'],
                          analysis = [], policy = dict(kind = 'choice')))
        else:
            send(ws, dict(type = 'closed', session = message['session']))


def test_transport_loss_reopens_from_committed_hand_and_retries_the_delta():
    streams = []
    other = dict(type = 'tsumo', actor = 0, pai = '5p')
    profile = dict(PROFILE, policy = 'choice')

    def opponent(ws):
        stream = []
        streams.append(stream)
        choice_engine(ws, profile, stream.extend, disconnect = len(streams) == 1)

    with listening(opponent) as port:
        session = BotSession(Endpoint('miai', '127.0.0.1', port, 'test'), profile, session_id, Connections())
        assert session.decide(SETTINGS, [DRAW], [DRAW], [DISCARD], role = 'play').event == DISCARD
        delta = [DISCARD, other]
        with pytest.raises(BotError):
            session.decide(SETTINGS, [DRAW, *delta], delta, [PASS], role = 'play')
        assert session.decide(SETTINGS, [DRAW, *delta], delta, [PASS], role = 'play').event == PASS
        session.close(completed = True)
    assert streams == [[DRAW], [DRAW, DISCARD, dict(other, pai = '?')]]


def test_timeout_retry_resends_the_recorded_hand_on_a_new_session():
    from types import SimpleNamespace
    from miai.riichi.local.bot_seats import BotCodec
    from miai.riichi.tests.outcomes import library
    from miai.riichi.tests.test_review_findings import position

    streams = []
    profile = dict(PROFILE, policy = 'choice', players = 4)

    def engine(ws):
        stream = []
        streams.append(stream)
        choice_engine(ws, profile, stream.extend, disconnect = False)

    with listening(engine) as port:
        session = BotSession(Endpoint('miai', '127.0.0.1', port, 'test'), profile, session_id, Connections())
        owner = SimpleNamespace(model = SimpleNamespace(players = 4, library = library()), identity = None)
        codec = BotCodec(owner, session, owner.model.library.bots(4)[0])
        history = position()
        state = SimpleNamespace(settings = dict(SETTINGS, seat = 0),
                                opening = dict(history[0], id = 0, num_players = 4, aka_flag = True),
                                events = history[1:])
        for _ in range(2):
            prepared = codec.prepare(state)
            codec.read(state, None, prepared, ends_at = None)
        session.close(completed = True)
    assert len(streams) == 2 and streams[0] == streams[1] and streams[0]


def test_settings_discovery_uses_selected_ip_and_only_offers_unambiguous_supported_models():
    requests = []

    def upgrade(ws, request):
        requests.append((ws.local_address[0], request.path))

    def opponent(ws):
        assert receive(ws) == HELLO
        send(ws, dict(HELLO, type = 'catalog', profiles = [
            PROFILE, dict(PROFILE, model = 'review', roles = ['review']),
            dict(PROFILE, model = 'other', players = 4), dict(PROFILE, model = 'unknown', policy = 'unknown'),
            dict(PROFILE, model = 'dup'), dict(PROFILE, model = 'dup', revision = 'another'),
            dict(PROFILE, model = 'value', policy = 'unknown'),
            dict(PROFILE, model = 'value', policy = 'unknown', revision = 'another'),
        ]))

    with serve(opponent, '127.0.0.2', 0, process_request = upgrade) as server:
        thread = Thread(target = server.serve_forever)
        thread.start()
        try:
            port = server.socket.getsockname()[1]
            connections = Connections()
            endpoint = Endpoint('miai', '127.0.0.2', port, '')
            probe = dict(players = 3, address = dict(protocol = 'miai', host = endpoint.host, port = port))
            result = subprocess.run([sys.executable, '-m', 'miai.riichi.local.bot_connection'],
                                    input = json.dumps(probe), text = True, capture_output = True, check = True)
            assert json.loads(result.stdout) == dict(duplicates = 2, models = [
                dict(model = 'test', roles = ['play']), dict(model = 'review', roles = ['review'])])
            profiles, duplicates = discover(endpoint, 3, connections, roles = {'review'})
            assert duplicates == 0
            assert [p['model'] for p in profiles] == ['review']
        finally:
            server.shutdown()
            thread.join()
    assert requests == [('127.0.0.2', '/miai'), ('127.0.0.2', '/miai')]
    assert Endpoint('miai', '::1', port, '').url == f'ws://[::1]:{port}/miai'


def test_connection_refusal_is_a_bot_failure():
    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1', 0))
        endpoint = Endpoint('miai', '127.0.0.1', reserved.getsockname()[1], '')
        with pytest.raises(BotError) as caught:
            discover(endpoint, 3, Connections(), roles = {'play'})
        assert isinstance(caught.value.__cause__, ConnectionRefusedError)


@pytest.mark.parametrize('floor', [20., 61.])
def test_external_wait_excludes_only_socket_time_from_the_delivery(monkeypatch, floor):
    now = [0.]
    reading, resume = Event(), Event()
    recv = ClientConnection.recv

    def slow_recv(ws):
        now[0] += 600.
        reading.set()
        assert resume.wait(5)
        return recv(ws)

    def opponent(ws):
        assert receive(ws) == DRAW
        send(ws, DISCARD)

    monkeypatch.setattr(ClientConnection, 'recv', slow_recv)

    async def scenario(ws):
        records = []
        timer = Watchdog(None, SimpleNamespace(record = lambda **kw: records.append(kw)), clock = lambda: now[0])
        message = SimpleNamespace(kind = PROBE, message_id = 'seat')
        async with timer.computing('seat', message, stage = None, floor = floor, fields = {}, expected_seconds = 0.):
            now[0] += floor - 1
            pending = asyncio.create_task(asyncio.to_thread(exchange, ws, DRAW))
            try:
                assert await asyncio.to_thread(reading.wait, 2)
                await asyncio.sleep(.15)
                assert not records
            finally:
                resume.set()
                assert await pending == DISCARD
            now[0] += 1
            async with asyncio.timeout(2):
                while not records:
                    await asyncio.sleep(.01)
            assert [r['event'] for r in records] == ['watchdog']
            assert records[0]['compute_s'] == floor

    with listening(opponent) as port:
        with Connections().connect(Endpoint('miai', '127.0.0.1', port, '')) as ws:
            asyncio.run(scenario(ws))


def test_review_asks_for_the_recorded_declaration_discard_when_the_bot_passed():
    from riichi_runtime.game.mjai_tiles import rules_action
    from miai.riichi.local.policy import review_policy

    reach = dict(type = "reach", actor = 1)
    choices = [DISCARD, dict(DISCARD, type = "reach_dahai")]
    profile = dict(PROFILE, roles = ["review"])
    seen = []
    progress = []

    def opponent(ws):
        assert receive(ws) == HELLO
        send(ws, dict(HELLO, type = "catalog", profiles = [profile]))
        for request in map(json.loads, ws):
            if request["type"] == "open":
                send(ws, dict(type = "ready", session = session_id(), profile = profile))
            elif request["type"] == "decide":
                seen.extend(request["events"])
                assert request["legal"] == (choices if request["seq"] == 1 else [DISCARD])
                p = [1., 0.] if request["seq"] == 1 else [1.]
                send(ws, dict(type = "decision", chosen = 0, seq = request["seq"], session = session_id(),
                              analysis = [], policy = dict(kind = "full", p = p)))
            else:
                send(ws, dict(type = "closed", session = session_id()))
    cut = rules_action(DISCARD)
    decisions = [SimpleNamespace(at = 0, events = choices, actions = [cut, rules_action(reach)], unjudged_reason = None),
                 SimpleNamespace(at = 1, events = [DISCARD], actions = [cut], unjudged_reason = None)]
    hand = SimpleNamespace(problem = None, start = 0, decisions = decisions)
    record = SimpleNamespace(events = [DRAW, reach, DISCARD], hands = [hand], issues = (), seat = 1)
    with listening(opponent) as port:
        session = BotSession(Endpoint("miai", "127.0.0.1", port, "test"), profile, session_id, Connections())
        result = review_policy(session, record, east = False, progress = lambda n, total: progress.append((n, total)))
    assert seen == [DRAW, reach]
    assert [(d.at, d.played, d.reason) for d in result.decisions] == [(0, 1, None), (1, 0, None)]
    assert progress == [(1, 2), (2, 2)]
