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
"""Desktop model selection for recorded analysis and table opponents."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import sqlite3
from threading import Lock
from typing import Callable, ClassVar, Literal

from riichi_runtime.seats.decision import UnknownSeat
from riichi_runtime.game.branch import Shuffle

from miai.riichi.game_book import NAME_LENGTH
from miai.riichi.local.bot_seats import BotSeat
from miai.riichi.local.bot_connection import BotError, Connections, Endpoint, discover
from miai.riichi.local.bots import BotSession
from miai.riichi.messages import SeatEvents, SeatStart
from miai.riichi.seat_tasks import SeatTasks
from miai.riichi.tables import TableCreation, TableGame, TableService, TableSession
from miai.server.database import Database


@dataclass(frozen = True)
class LocalBot:
    model: str

    def fingerprint(self, revision: str) -> str:
        return hashlib.sha256(json.dumps([revision, self.model]).encode()).hexdigest()


def remote_projection_bot(library, players: int) -> str:
    """Project the remote player's legal moves with the local catalog for this table size."""
    return library.bots(players)[0]


@dataclass(frozen = True)
class RemoteScoring:
    # MIAI Protocol v2 defines place bonuses in raw points and action values in pt.
    points_per_pt: ClassVar[int] = 10000
    place_points: tuple[float, ...]

    def pt(self, value: float) -> float:
        return value


@dataclass(frozen = True)
class Opponent:
    endpoint: Endpoint
    profile: dict

    @classmethod
    def read(cls, value: dict) -> LocalBot | Opponent:
        if "model" in value:
            return LocalBot(**value)
        return cls(Endpoint(**value['endpoint']), value['profile'])

    def scoring(self) -> RemoteScoring:
        return RemoteScoring(tuple(next((item["points"] for item in self.profile["analysis"]
                                        if item["kind"] == "places"), ())))

    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys = True).encode()).hexdigest()


def selected_opponent(slot: dict, players: int, connections: Connections, role: Literal['play', 'review']) -> LocalBot | Opponent | None:
    if slot == {'protocol': 'integrated'}:
        return None
    if slot["protocol"] == "mikiri":
        return LocalBot(slot["model"])
    endpoint = Endpoint(**slot)
    profiles, _ = discover(endpoint, players, connections, roles = {role})
    for profile in profiles:
        if profile['model'] == endpoint.model:
            return Opponent(endpoint, profile)
    raise BotError('Select an available model for this table size.')


class Bindings:
    """Keep the selected profile with pending local seats and analysis jobs."""

    def __init__(self, db: Database) -> None:
        self.db = db
        with db.connection() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS desktop_opponents (seat TEXT PRIMARY KEY, binding TEXT NOT NULL)')

    def assign(self, seat: str, opponent: LocalBot | Opponent) -> None:
        with self.db.write_transaction() as conn:
            self.assign_in(conn, seat, opponent)

    @staticmethod
    def assign_in(conn: sqlite3.Connection, seat: str, opponent: LocalBot | Opponent) -> None:
        value = json.dumps(asdict(opponent), sort_keys = True)
        conn.execute('INSERT OR IGNORE INTO desktop_opponents VALUES (?, ?)', (seat, value))
        if conn.execute('SELECT binding FROM desktop_opponents WHERE seat=?', (seat,)).fetchone()[0] != value:
            raise BotError('An accepted operation cannot change its engine.')

    def read(self, seat: str) -> LocalBot | Opponent | None:
        with self.db.connection() as conn:
            row = conn.execute('SELECT binding FROM desktop_opponents WHERE seat=?', (seat,)).fetchone()
        return None if row is None else Opponent.read(json.loads(row[0]))


class BoundTasks(SeatTasks):
    def __init__(self, tasks: SeatTasks, bindings: Bindings, opponent: Opponent) -> None:
        super().__init__(tasks.decisions)
        self.bindings, self.opponent = bindings, opponent

    async def choose(self, seat_id: str, request_id: str, op: Literal['start', 'decide'],
                     args: SeatStart | SeatEvents, record_id: str) -> dict:
        if op == 'start':
            await asyncio.to_thread(self.bindings.assign, seat_id, self.opponent)
        return await super().choose(seat_id, request_id, op, args, record_id)

    async def close_after(self, seat_id: str, request_id: str, record_id: str, **pending) -> None:
        if pending['op'] == 'start':
            await asyncio.to_thread(self.bindings.assign, seat_id, self.opponent)
        await super().close_after(seat_id, request_id, record_id, **pending)


class DesktopTables(TableService):
    def __init__(self, *, bindings: Bindings, **kwargs) -> None:
        super().__init__(**kwargs)
        self.bindings = bindings

    async def _open_table(self, header: dict, shuffle: Shuffle, *, creation: TableCreation) -> dict:
        key = 'review/' + header['branch']['review'] if 'branch' in header else creation.id
        opponent = await asyncio.to_thread(self.bindings.read, key)
        if opponent is not None:
            label = (f"Miai {opponent.model}" if isinstance(opponent, LocalBot) else opponent.endpoint.model)[:NAME_LENGTH]
            names = [name if seat == header['seat'] else label for seat, name in enumerate(header['names'])]
            header = dict(header, names = names, desktop_opponent = asdict(opponent))
        return await super()._open_table(header, shuffle, creation = creation)

    def opponent_label(self, style: str) -> str:
        # The private binding supplies the name when opening the table.
        return "" if style == "custom" else super().opponent_label(style)

    def seat_bot(self, header: dict, style: str) -> str:
        if style != "custom":
            return super().seat_bot(header, style)
        opponent = Opponent.read(header['desktop_opponent'])
        return opponent.model if isinstance(opponent, LocalBot) else opponent.endpoint.model

    def scoring(self, game: TableGame, players: int):
        tasks = next(iter(game.bots.values())).seat_tasks
        if isinstance(tasks, BoundTasks):
            return tasks.opponent.scoring()
        return super().scoring(game, players)

    def _dealt(self, header: dict, *, code: str, shuffle: Shuffle) -> TableGame:
        game = super()._dealt(header, code = code, shuffle = shuffle)
        if 'desktop_opponent' in header:
            opponent = Opponent.read(header['desktop_opponent'])
            if isinstance(opponent, Opponent):
                tasks = BoundTasks(self.seat_tasks, self.bindings, opponent)
                for seat in game.bots.values():
                    seat.seat_tasks = tasks
        return game

    def _make_session(self, **kwargs) -> TableSession:
        session = super()._make_session(**kwargs)
        tasks = next(iter(session.game.bots.values())).seat_tasks
        if isinstance(tasks, BoundTasks):
            session.bot = replace(session.bot, backend = tasks.opponent.endpoint.protocol,
                                  version = 'legacy',
                                  checkpoint = tasks.opponent.fingerprint())
        return session


class TableOpponents:
    """Only internal table calls may reach user bots. The public Action client stays integrated."""

    def __init__(self, integrated, bindings: Bindings, new_id: Callable[[], str], connections: Connections, library) -> None:
        self.integrated, self.bindings, self.new_id = integrated, bindings, new_id
        self.connections, self.library = connections, library
        self.bots: dict[str, BotSeat] = {}
        self.lock = Lock()
        self.opening: Counter[str] = Counter()

    def start(self, seat_id, request_id, events, **settings):
        opponent = self.bindings.read(seat_id)
        if opponent is None:
            return self.integrated.start(seat_id, request_id, events, **settings)
        # A seat is registered before Riichi runtime creates its storage record. An idle sweep must not
        # take this interval for abandonment, even with two deliveries of the same start.
        with self.lock:
            if seat_id not in self.bots:
                players = events[0]['num_players']
                projection = remote_projection_bot(self.library, players)
                owner = self.integrated.seats[players, projection]
                session = BotSession(opponent.endpoint, opponent.profile, self.new_id, self.connections)
                self.bots[seat_id] = BotSeat(owner, session, projection)
            bot = self.bots[seat_id]
            self.opening[seat_id] += 1
        try:
            return bot.start(seat_id, request_id, events, **settings)
        finally:
            with self.lock:
                self.opening[seat_id] -= 1
                if not self.opening[seat_id]:
                    del self.opening[seat_id]

    def decide(self, seat_id, request_id, events, *, timelimit):
        source = self.bots.get(seat_id)
        if source is None:
            if self.bindings.read(seat_id) is not None:
                raise UnknownSeat(seat_id)
            source = self.integrated
        return source.decide(seat_id, request_id, events, timelimit = timelimit)

    def close(self, seat_id: str) -> None:
        with self.lock:
            bot = self.bots.pop(seat_id, None)
        self.integrated.close(seat_id)
        if bot is not None:
            bot.codec.bot.close(completed = True)

    def collect(self, storage) -> None:
        with self.lock:
            living = {record.seat_id for record in storage.list()}
            expired = [self.bots.pop(seat) for seat in self.bots.keys() - living - self.opening.keys()]
        for bot in expired:
            bot.codec.bot.close(completed = False)

    def shutdown(self) -> None:
        for bot in self.bots.values():
            bot.codec.bot.close(completed = False)
        self.bots.clear()
