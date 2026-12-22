#!/usr/bin/env python3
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
"""A tiny viewer process for the Node and Electron lifecycle tests."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import select
import sys

from fastapi import FastAPI, Request, Response, WebSocket
from fastapi.responses import HTMLResponse
import uvicorn

from miai.riichi.local.bot_connection import Connections
from miai.riichi.local.desktop import DesktopServer, bound_socket, parent_pipes
from miai.server.errors import player_http_error
from miai.server.protocol import PageProtocol, identity_for

assert sys.argv[1:4] == ['-m', 'miai.riichi.local.desktop', '--data']
data = Path(sys.argv[4])
assert sys.argv[5] == '--port'
port = int(sys.argv[6])
executable = Path(sys.argv[0])
if executable.name == 'python3':
    assert port == 0
    models = executable.parents[2] / 'app' / 'models'
else:
    models = data / 'models'
assert sys.argv[7:] == ['--models', str(models)]


@asynccontextmanager
async def lifespan(app):
    while (data / 'hold').exists():
        if select.select([sys.stdin], [], [], 0.05)[0]:
            assert sys.stdin.buffer.read(1) == b''
            (data / 'quit-during-warmup').touch()
            break
    catalog = {str(n): [dict(label = 'Miai A', roles = ['play', 'review'],
                            slot = dict(protocol = 'integrated'), mode = 'first')] for n in (3, 4)}
    (data / 'comparisons.json').write_text(json.dumps(catalog))
    (data / 'library' / 'games').mkdir(parents = True, exist_ok = True)
    (data / 'warmed').touch()
    try:
        yield
    finally:
        (data / 'drained').touch()


app = FastAPI(lifespan = lifespan)
app.add_middleware(PageProtocol, protocol = identity_for('riichi'))


@app.get('/')
async def home():
    (data / 'loaded').touch()
    return HTMLResponse('<title>Private viewer fixture</title>')


@app.get('/api/human-check')
async def services() -> dict:
    return dict(site_key = None, majsoul_links = True, tenhou_dispatch = False, health = False)


@app.get('/api/reviews/{id}')
async def review(id: str) -> dict:
    """One opening draw with a recommendation and both kinds of analysis."""
    sanma = (data / 'sanma').exists()
    hand = ([f'{n}p' for n in range(1, 10)] + ['1s', '2s', '3s', 'E'] if sanma else
            [f'{n}m' for n in range(1, 10)] + ['1p', '3p', '5p', '7p'])
    names = ['Iris', 'Rose', 'Reed'] if sanma else ['Iris', 'Rose', 'Reed', 'Lily']
    players = len(names)
    events = [dict(type = 'start_game', names = names),
              dict(type = 'start_kyoku', bakaze = 'E', kyoku = 1, honba = 0, kyotaku = 0, oya = 0,
                   scores = [35000 if sanma else 25000] * players, tehais = [hand] * players, dora_marker = 'E'),
              dict(type = 'tsumo', actor = 0, pai = '9p')]
    discard = dict(type = 'dahai', actor = 0, pai = '9p', tsumogiri = True)
    if sanma:
        events.extend([discard, dict(type = 'ryukyoku', reason = 'exhaustive', deltas = [0] * players, tehais = [hand] * players)])
    option = dict(event = discard, p = 1, classes = [100] * 32, reward = 0)
    decision = dict(at = 2, played = 0, matched = True, bad = False, options = [option], speculative_discards = [])
    tiles = dict(at = 2, tiles = [dict(pai = '9p', seats = [[100] * 6] * (players - 1))])
    result = dict(format = 4, names = names, miai_seats = [], seat = 0, mode = 'first', bot_name = 'Miai A',
                  east = True, events = events, results = [], decisions = [decision], tiles = [tiles],
                  summary = dict(decisions = 1, matched = 1, bad = 0, agreement = 1),
                  place_points = [], points_per_pt = None)
    source = data / 'edit-source'
    if source.exists():
        result['edited'] = dict(review = source.read_text(), focus = 2, edited = [], belief = None,
                                completion = dict(belief = 'own_draws', fields = []))
    return dict(id = id, reviewer = 'miai', status = 'done', review = result)


@app.post('/api/edits/check')
async def check_edit() -> dict:
    return dict(conflict = None)


@app.post('/api/logs')
async def logs(request: Request, response: Response, body: dict) -> dict:
    assert 'x-miai-local-read' not in request.headers
    with (data / 'links').open('a') as output:
        print(body['link'], file = output)
    while (data / 'hold-link').exists():
        if await request.is_disconnected():
            (data / 'cancelled').touch()
            break
        await asyncio.sleep(.01)
    answer = json.loads((data / 'link-answer.json').read_bytes())
    if answer == 'unsupported':
        raise player_http_error(400, 'log_unsupported', 'Unsupported rules.')
    if answer is None:
        raise player_http_error(502, 'log_fetch_failed', 'Cannot read this game.')
    response.headers['X-Miai-Local-Delivery'] = 'chosen' if answer['seat'] is not None else 'unselected'
    return answer


@app.post('/desktop/received')
async def received(request: Request) -> Response:
    with (data / 'delivered').open('a') as output:
        print(request.headers['x-miai-local-delivery'], file = output)
    return Response(status_code = 204)


@app.post('/exit')
async def exit_service():
    import faulthandler
    assert faulthandler.is_enabled()
    print("Traceback (most recent call last):\n" + "  frame\n" * 100 + "ValueError: 東 <test>", file = sys.stderr)
    print('fixture review stopped', file = sys.stderr, flush = True)
    os._exit(75)


@app.post('/probe')
async def probe(request: Request) -> list[object]:
    return [request.scope['server'][1], request.headers['host'], await request.json()]


@app.websocket('/ws/rooms/test')
async def room(socket: WebSocket) -> None:
    await socket.accept()
    await socket.send_json([socket.scope['server'][1], socket.headers['origin'], await socket.receive_json()])
    await socket.close()


if __name__ == '__main__':
    config = uvicorn.Config(app, host = '127.0.0.1', port = port, lifespan = 'on', log_level = 'error')
    owner = parent_pipes()
    with bound_socket(owner, port) as listener:
        DesktopServer(config, owner, Connections()).run(sockets = [listener])
