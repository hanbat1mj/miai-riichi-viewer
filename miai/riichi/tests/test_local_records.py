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
"""Desktop diagnostics must not be another library or credential store."""

import asyncio
import json
import tomllib
from types import SimpleNamespace

from fastapi import FastAPI, Request
import httpx
import pytest

from miai.requests.middleware import facts, RequestLogMiddleware
from miai.requests.store import RequestStore
from miai.riichi.action_inputs import MJAI_HISTORY
from miai.riichi.local.records import LocalSender, logging_to
from miai.server.action_follow import CallHistory, FollowStats
from miai.server.faults import Faults
from miai.server.revision import ROOT


@pytest.mark.parametrize("free_delta, expected", [
    (0, dict(answered = 2, followed = 1, departed = 1)),
    (-1, dict(answered = None, followed = None, departed = None)),
])
def test_diagnostics_keep_route_templates_and_action_statistics(tmp_path, monkeypatch, free_delta, expected):
    # Check both sides of the diagnostics threshold independently of the runner's disk.
    with (ROOT / "miai/deploy.toml").open("rb") as stream:
        reserve = tomllib.load(stream)["requests"]["free_disk_bytes"]
    usage = SimpleNamespace(free = reserve + free_delta)
    monkeypatch.setattr("miai.riichi.local.records.shutil", SimpleNamespace(disk_usage = lambda path: usage))
    root = tmp_path / 'logs' / 'requests'
    now = 1800000000
    sender = LocalSender(clock = lambda: now)
    app = FastAPI()
    app.add_middleware(RequestLogMiddleware, service = 'riichi', sender = sender)
    player = 'a' * 32
    discard = dict(type = 'dahai', actor = 0, pai = '2p', tsumogiri = False)

    @app.post('/api/reviews/{review}/simulate')
    async def simulate(request: Request):
        facts(request)['refs'] = dict(player = player)
        return await request.json()

    @app.post('/api/act/batch')
    @app.post('/api/act/options')
    async def action(request: Request):
        facts(request)['query_count'] = len((await request.json())['queries'])
        return dict(answers = [dict(player = player, action = dict(discard, meta = 'private-options'))])

    async def run():
        async with logging_to(root, sender), httpx.AsyncClient(
                transport = httpx.ASGITransport(app = app), base_url = 'http://viewer') as client:
            response = await client.post('/api/reviews/private-id/simulate?url=private-link',
                headers = {'X-Human-Check': 'altcha private-proof', 'X-Miai-Receipt': 'private-receipt', 'User-Agent': 'private-agent'},
                json = dict(log = ['private-game'], player_token = 'private-token'))
            assert response.json()['log'] == ['private-game'] and response.headers['x-request-id']
            start = dict(type = 'start_game', id = 0, num_players = 3, aka_flag = True, names = ['private-name'])
            deal = dict(type = 'start_kyoku', tehais = [['private-hand']])
            for route, events in [('batch', [start, deal]), ('options', [discard]), ('batch', [dict(discard, pai = '1p')])]:
                response = await client.post('/api/act/' + route, json = dict(queries = [
                    dict(player = player, input = dict(events = events))]))
                assert response.status_code == 200
            Faults(None, service = 'riichi', request_log = sender).record('review_failed', 'private-detail', place = 'review')

    asyncio.run(run())
    assert {path.name for path in root.rglob('*') if path.is_file()} == {'riichi.people.jsonl', 'riichi.act.jsonl', 'fault.jsonl'}
    store = RequestStore(root)
    rows = list(store.records(now, now))
    assert 'private-' not in json.dumps(rows) and player not in json.dumps(rows)
    assert next(row for row in rows if row['kind'] == 'fault')['fault_kind'] == 'review_failed'
    row, = store.records(now, now, stream = 'riichi.people')
    assert row['route'] == '/api/reviews/{review}/simulate' and 'request' not in row and 'response' not in row
    assert CallHistory(store, 'riichi').read(now + 1).counts() == dict(calls = 3, addresses = 1)
    report = FollowStats(store, 'riichi', MJAI_HISTORY).compute(now + 1)
    assert report.counts() == expected


def test_full_log_preserves_existing_files_and_drains_on_shutdown(tmp_path):
    previous = tmp_path / 'faults.json'
    previous.write_bytes(b'legacy')
    sender = LocalSender()
    sender.job(service = 'riichi', job_class = 'review', event = 'started', job_id = 'review')
    sender.records.put(None)
    sender.drain(tmp_path, max_bytes = 6, free_disk_bytes = 0)
    assert sender.records.empty()
    assert list(tmp_path.iterdir()) == [previous] and previous.read_bytes() == b'legacy'


def test_disk_full_does_not_stop_the_viewer_or_replace_old_diagnostics(tmp_path, monkeypatch, caplog):
    sender = LocalSender()
    for job in ('one', 'two'):
        sender.job(service = 'riichi', job_class = 'review', event = 'started', job_id = job)
    sender.records.put(None)

    def full(path, flags):
        raise OSError('no space')

    monkeypatch.setattr('miai.riichi.local.records.private_file', full)
    sender.drain(tmp_path, max_bytes = 4096, free_disk_bytes = 0)
    assert sender.records.empty() and 'Could not append local request diagnostics' in caplog.text
    assert not list(tmp_path.rglob('*.jsonl'))


def test_socket_capture_only_records_the_local_route_and_counts():
    from unittest.mock import AsyncMock

    async def run(accepted):
        rows = []
        sender = SimpleNamespace(clock = lambda: 1800000000, request_id = lambda: "fixed", send = rows.append)
        scope = dict(type = "websocket", path = "/ws/rooms/private-room", state = {})

        async def app(scope, receive, send):
            scope["route"] = SimpleNamespace(path = "/ws/rooms/{code}")
            noted = scope["state"]["request_log"]
            noted.update(player_token = "private-token", seat = 2)
            if not accepted:
                noted["error_code"] = "invalid_request"
                await send(dict(type = "websocket.close", code = 1008))
                return
            await receive()
            noted["accepted"] = True
            await send(dict(type = "websocket.send", text = "private-hand"))
            await receive()

        receive = AsyncMock(side_effect = [dict(type = "websocket.receive", text = "private-hello"),
                                           dict(type = "websocket.disconnect", code = 1001)])
        middleware = RequestLogMiddleware(app, service = "riichi", sender = sender)
        await middleware(scope, receive, AsyncMock())
        assert all(row["route"] == "/ws/rooms/{code}" and "seat" not in row for row in rows)
        assert "private-" not in json.dumps(rows)
        return rows

    opened, closed = asyncio.run(run(True))
    assert (opened["event"], closed["event"]) == ("open", "close")
    assert (closed["closed_by"], closed["close_code"], closed["messages_in"], closed["messages_out"]) == ("client", 1001, 1, 1)
    refused, closed = asyncio.run(run(False))
    assert (refused["event"], closed["event"]) == ("refused", "close")
    assert (closed["closed_by"], closed["close_code"], closed["error_code"]) == ("server", 1008, "invalid_request")
