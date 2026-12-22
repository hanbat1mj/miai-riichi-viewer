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
"""Bind a desktop analysis to the selected engine revision before publication."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from functools import partial
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Callable, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from miai.requests.middleware import facts
from miai.riichi.admission import Asker, Entry, LocalAdmission
from miai.riichi.analysis_routes import checked, read_tenhou, submit_edit_review, submit_review
from miai.riichi.backend import Backend
from miai.riichi.broker_reviews import BrokerReviews
from miai.riichi.game_book import ROOM_PLAYERS
from miai.riichi.local import majsoul
from miai.riichi.local.bot_connection import BotError, Connections
from miai.riichi.local.bots import BotSession
from miai.riichi.local.opponents import Bindings, LocalBot, Opponent, remote_projection_bot, selected_opponent
from miai.riichi.local.policy import review_policy
from miai.riichi.messages import REVIEW_MODES, BotMode, EditReview, ReviewRun
from miai.riichi.modes import BOT_IDS, bot_for, catalog_revision
from miai.riichi.review_requests import MAJSOUL, MAJSOUL_HOSTS, refused, review_players
from miai.riichi.server.room_routes import check_table_capacity, submit_table
from miai.riichi.table_commands import TableGateway
from miai.riichi.wire import EditRequest, OpenedTable, ReviewProgress, ReviewRequest, TableRequest
from miai.riichi.worker.prepare_handlers import PrepareHandlers
from miai.riichi.worker.review_handlers import ReviewHandlers
from miai.server.broker.commands import Receipt
from miai.server.broker.jobs import JobTable
from miai.server.errors import PlayerError
from miai.server.protocol import PageRouter


async def read_desktop_link(request: Request, text: str, *, pending: majsoul.PendingReads) -> Response:
    """Read Mahjong Soul links through the site. Keep the game and any subsequent review local."""
    if urlsplit(text).hostname not in MAJSOUL_HOSTS:
        return await read_tenhou(request, text)
    state = request.app.state.gateway
    state.request_facts(request).setdefault('refs', {})['site'] = MAJSOUL
    reading = asyncio.create_task(majsoul.read_link(text, pending = pending, logs = state.logs, origins = state.origins))

    # FastAPI has consumed the link body. Stop waiting for a challenge or a result when its window goes away.
    async def disconnected() -> None:
        while True:
            if (await request.receive())['type'] == 'http.disconnect':
                # Cancel before a concurrently finishing proof can submit in the next event loop turn.
                reading.cancel()
                return

    closed = asyncio.create_task(disconnected())
    try:
        done, _ = await asyncio.wait((reading, closed), return_when = asyncio.FIRST_COMPLETED)
        if closed in done:
            closed.result()
            return Response(status_code = 499)
        return reading.result()
    finally:
        closed.cancel()
        if not reading.cancelling():
            reading.cancel()
        await asyncio.gather(closed, reading, return_exceptions = True)


@dataclass(frozen = True)
class Engines:
    choices: Path
    bindings: Bindings
    catalog_connections: Connections
    connections: Connections
    new_id: Callable[[], str]

    def sync_catalog(self, library) -> None:
        """Rebuild only the engine-owned rows. Remote entries belong to the user."""
        previous = json.loads(self.choices.read_bytes()) if self.choices.exists() else {"3": [], "4": []}
        catalog = {}
        for players in (3, 4):
            modes = {BOT_IDS[mode]: mode for mode in REVIEW_MODES[players]}
            rows = []
            for bot in library.bots(players):
                slot = dict(protocol = "integrated") if bot in modes else dict(protocol = "mikiri", model = bot)
                rows.append(dict(label = f"Miai {bot}", roles = ["play", "review"], slot = slot,
                                 mode = modes.get(bot, "custom")))
            catalog[str(players)] = rows + [dict(row, mode = "custom") for row in previous[str(players)] if row["slot"]["protocol"] == "miai"]
        pending = self.choices.with_suffix(".tmp")
        pending.write_text(json.dumps(catalog, ensure_ascii = False, separators = (",", ":")), encoding = "utf-8")
        pending.replace(self.choices)

    def projection_bot(self, id: str, mode: str, library, players: int) -> str:
        chosen = self.engine(id)
        if isinstance(chosen, LocalBot):
            return chosen.model
        if isinstance(chosen, Opponent):
            return remote_projection_bot(library, players)
        return bot_for(players, mode)

    def engine(self, id: str) -> LocalBot | Opponent | None:
        return self.bindings.read('review/' + id)


@dataclass(frozen = True)
class SelectedReviewer(Asker):
    engine: LocalBot | Opponent


class DesktopAdmission(LocalAdmission):
    """Commit the selected engine together with its job, before a worker can see either."""

    def enter_in(self, conn: sqlite3.Connection, jobs: JobTable, entry: Entry, asker: Asker) -> int | None:
        row = super().enter_in(conn, jobs, entry, asker)
        if isinstance(asker, SelectedReviewer):
            Bindings.assign_in(conn, 'review/' + entry.id, asker.engine)
        return row


@dataclass(frozen = True)
class DesktopBackend(Backend):
    engines: Engines

    def make_reviews(self, publisher) -> BrokerReviews:
        return DesktopReviews(self.jobs, publisher, self.stores, schemas = self.events.schemas, admission = self.admission,
                              engines = self.engines)


def selected_revision(engine: LocalBot | Opponent, players: int, models: dict) -> str:
    if isinstance(engine, LocalBot):
        return engine.fingerprint(models[str(players)][engine.model])
    return engine.fingerprint()


class DesktopReviews(BrokerReviews):
    def __init__(self, *args, engines: Engines, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.engines = engines

    def reviewer(self, result: str) -> str:
        return 'external' if isinstance(self.engines.engine(result), Opponent) else 'miai'

    def branch_source(self, id: str, *, now: float) -> dict:
        result, payload = self.completed(id, now = now)
        engine = self.engines.engine(result)
        if isinstance(engine, Opponent):
            raise PlayerError('branch_unavailable', 'Select an integrated bot to continue this hand.')
        if isinstance(engine, LocalBot) and result != id:
            self.engines.bindings.assign('review/' + id, engine)
        return payload

    def table_model(self, request: ReviewRun, pool: dict, header: dict, asker: Asker) -> tuple[str | None, Asker]:
        if "desktop_opponent" not in header:
            return self.analysis_model(request, pool, asker)
        engine = Opponent.read(header["desktop_opponent"])
        if isinstance(engine, Opponent) and "review" not in engine.profile["roles"]:
            raise PlayerError("service_unavailable", "Choose a review model in the game library.")
        return self.selected_reviewer(engine, pool, len(header["styles"]), asker)

    def model_for_selection(self, selection: Selection, request: ReviewRun | EditReview, pool: dict,
                            asker: Asker) -> tuple[str | None, Asker]:
        models = pool["models"]
        players = review_players(request)
        if players is None:
            return None, asker
        engine = selection.resolve(self.engines, players, mode = request.mode, role = 'review')
        if engine is None:
            return catalog_revision(players, request.mode, models), asker
        return self.selected_reviewer(engine, pool, players, asker)

    def simulation_model(self, review: str, mode: str, players: int, pool: dict, asker: Asker) -> tuple[str, Asker]:
        engine = self.engines.engine(review)
        if isinstance(engine, LocalBot):
            return self.selected_reviewer(engine, pool, players, asker)
        return super().simulation_model(review, mode, players, pool, asker)

    @staticmethod
    def selected_reviewer(engine: LocalBot | Opponent, pool: dict, players: int, asker: Asker) -> tuple[str, SelectedReviewer]:
        model = selected_revision(engine, players, pool["models"])
        return model, SelectedReviewer(asker.address, asker.ask, asker.facts, engine)


class Selection(BaseModel):
    """Use the original index in the complete list for this table size."""

    revision: str
    index: int

    def resolve(self, engines: Engines, players: int, *, mode: str, role: Literal['play', 'review']) -> LocalBot | Opponent | None:
        try:
            slot = self.slot(engines.choices, players, mode = mode, role = role)
            return selected_opponent(slot, players, engines.catalog_connections, role)
        except (BotError, OSError, ValueError, KeyError) as error:
            raise PlayerError('service_unavailable', 'Check the selected model in Settings.') from error

    def slot(self, choices: Path, players: int, *, mode: str, role: str) -> dict:
        raw = choices.read_bytes()
        if hashlib.sha256(raw).hexdigest() != self.revision:
            raise BotError('The comparison list changed.')
        items = json.loads(raw)[str(players)]
        if not 0 <= self.index < len(items):
            raise BotError('Unknown comparison.')
        item = items[self.index]
        if role not in item['roles'] or item['mode'] != mode:
            raise BotError('The model does not support this role or mode.')
        return item['slot']


class LocalReview(ReviewRequest):
    mode: BotMode


class LocalEdit(EditRequest):
    mode: BotMode


class LocalRoom(TableRequest):
    style: BotMode


class SelectedReview(Selection):
    request: LocalReview


class SelectedEdit(Selection):
    request: LocalEdit


class SelectedRoom(Selection):
    request: LocalRoom


def install_model_routes(app: FastAPI, tables: TableGateway, engines: Engines) -> None:
    """Only the desktop can select an engine for an individual request."""
    page = PageRouter()

    @page.post('/api/local/rooms', responses = {202: {"model": Receipt}})
    async def open_room(body: SelectedRoom, request: Request) -> OpenedTable:
        table = body.request
        check_table_capacity(table, tables)
        admission = request.app.state.gateway.admission
        await admission.check(request)
        players = ROOM_PLAYERS[table.mode]
        request_id = facts(request).get('request_id') or engines.new_id()

        def bind() -> None:
            opponent = body.resolve(engines, players, mode = table.style, role = 'play')
            if opponent is not None:
                # The binding must be durable before the command can reach the table worker.
                creation = tables.commands.message_id('open', request_id, '')
                engines.bindings.assign(creation, opponent)

        try:
            await asyncio.to_thread(bind)
        except PlayerError as error:
            raise refused(error) from None
        return await submit_table(table, request, tables, admission, request_id = request_id)

    @page.post('/api/local/reviews')
    async def compare(body: SelectedReview, request: Request) -> ReviewProgress:
        reviews: DesktopReviews = request.app.state.gateway.reviews
        return await submit_review(body.request, request, partial(reviews.model_for_selection, body),
                                   client = await checked(request, body.request))

    @page.post('/api/local/edits/review')
    async def compare_edit(body: SelectedEdit, request: Request) -> ReviewProgress:
        reviews: DesktopReviews = request.app.state.gateway.reviews
        return await submit_edit_review(body.request, request, partial(reviews.model_for_selection, body),
                                        client = await checked(request, body.request))

    app.include_router(page)


class DesktopPrepare(PrepareHandlers):
    def __init__(self, *, engines: Engines, **kwargs) -> None:
        super().__init__(**kwargs)
        self.engines = engines

    def projection_bot(self, id: str, mode: str, players: int) -> str:
        return self.engines.projection_bot(id, mode, self.library, players)


class DesktopHandlers(ReviewHandlers):
    def projection_bot(self, id: str, mode: str, players: int) -> str:
        return self.engines.projection_bot(id, mode, self.library, players)

    def __init__(self, *, engines: Engines, **kwargs) -> None:
        super().__init__(**kwargs)
        self.engines = engines

    def revision(self, id: str, players: int, mode: str) -> str:
        engine = self.engines.engine(id)
        if engine is None:
            return super().revision(id, players, mode)
        return selected_revision(engine, players, self.models)

    def review_result(self, message, input) -> str:
        return self.bind_result(message.message_id, super().review_result(message, input))

    def simulation_result(self, message) -> str:
        return self.bind_result(message.body.simulate.review, super().simulation_result(message))

    def bind_result(self, source: str, result: str) -> str:
        if source != result:
            engine = self.engines.engine(source)
            if engine is not None and self.engines.engine(result) != engine:
                self.engines.bindings.assign("review/" + result, engine)
        return result

    def presentation(self, id: str, players: int, bot: str):
        engine = self.engines.engine(id)
        if isinstance(engine, Opponent):
            return engine.endpoint.model, engine.scoring()
        return super().presentation(id, players, bot)

    def evaluate(self, id: str, prepared, *, east: bool):
        engine = self.engines.engine(id)
        if not isinstance(engine, Opponent):
            return super().evaluate(id, prepared, east = east)
        bot = BotSession(engine.endpoint, engine.profile, self.engines.new_id, self.engines.connections)
        began = time.monotonic()

        def progress(completed: int, total: int) -> None:
            # The displayed ETA includes the sequential round trips to the selected bot.
            estimate = (time.monotonic() - began) * total / completed
            self.jobs.prepared(id, events = len(prepared.events), expected_seconds = estimate)

        return review_policy(bot, prepared, east = east, progress = progress)
