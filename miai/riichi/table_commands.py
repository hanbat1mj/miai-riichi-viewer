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
"""producer and gateway facade for the Riichi live-table worker (``riichi.table.cmd.v4``)."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from pathlib import Path

from starlette.responses import Response

from miai.riichi.game_book import GameBook
from miai.riichi.game_logs import GameLogs
from miai.riichi.messages import (
    TABLE_QUEUE,
    Kind,
    SCHEMAS,
    TableAction,
    TableCommand,
    TableFromReview,
    TableLeave,
    TableOpen,
)
from miai.riichi.miai_seats import MiaiSeats, promised_table_seats
from miai.riichi.table_opening import TableCapacity, check_table_style, checked_open_name
from miai.server.bot import BotIdentity
from miai.server.broker.client import Publisher
from miai.server.broker.commands import new_receipt
from miai.server.broker.messages import Message
from miai.server.errors import PlayerError
from miai.server.room_store import RoomRow, RoomStore
from miai.server.table_commands import TableCommandsBase
from miai.server.thread_work import run_threaded


log = logging.getLogger("miai.riichi.table_commands")


class TableCommands(TableCommandsBase):
    def __init__(self, client: Publisher | None = None, *, queue: str = TABLE_QUEUE) -> None:
        super().__init__(client, queue = queue, kind = Kind.TABLE, schemas = SCHEMAS)


def table_bots(settings: dict) -> dict[int, BotIdentity]:
    # A table may contain multiple styles. Preserve the complete release assignment.
    result = {}
    for size, bots in settings["mikiri_bots"].items():
        paths = {bot: str(Path(settings["checkpoint"]) / settings["mikiri_models"][key]) for bot, key in bots.items()}
        result[int(size)] = BotIdentity(backend = settings["bot_backend"], version = settings["bot_version"],
                                       checkpoint = json.dumps(paths, sort_keys = True))
    return result


class TableGateway:
    """Thin facade used by ``miai.riichi.server``: reads SQLite + ``games.log`` and submits commands."""

    @classmethod
    def from_settings(cls, settings: dict, bots: dict[int, BotIdentity], seats: MiaiSeats) -> TableGateway:
        return cls(database = Path(settings["database"]), directory = Path(settings["table_dir"]),
                   logs = GameLogs(Path(settings["game_log_dir"])), commands = TableCommands(),
                   bots_by_players = bots, seats = seats,
                   min_available_mb = int(settings["table_min_available_mb"]))

    def __init__(
        self,
        *,
        database: Path | str,
        directory: Path | str,
        commands: TableCommands,
        logs: GameLogs,
        bots_by_players: dict[int, BotIdentity],
        seats: MiaiSeats,
        min_available_mb: int,
    ) -> None:
        self.capacity = TableCapacity(min_available_mb, log)
        self.store = RoomStore(database, table_queue = commands.queue, decision_field = "turn")
        self.directory = Path(directory)
        self.directory.mkdir(parents = True, exist_ok = True)
        self.book = GameBook(self.directory / "games.log")
        self.commands = commands
        self.logs = logs
        self.bots_by_players = bots_by_players
        self.seats = seats

    def playing(self) -> int:
        return self.store.count_active()

    def promised_seats(self) -> int:
        return promised_table_seats(self.store)

    def stage_open_in(self, conn: sqlite3.Connection, message: Message, address: str) -> str:
        return self.store.commands.accept_in(conn, self.commands.queue, message, token = new_receipt())

    async def _open_table(
        self, op: str, args: TableOpen | TableFromReview, *, address: str, request_id: str
    ) -> Response:
        command = TableCommand(op = op, args = args)
        message = self.commands.message(command, request_id = request_id, code = "")

        def stage() -> str:
            with self.store.db.write_transaction() as conn:
                return self.stage_open_in(conn, message, address)

        return self.store.commands.accepted(await run_threaded(stage))

    async def open(
        self,
        *,
        mode: str,
        length: str,
        style: str,
        display_name: str,
        client: str,
        request_id: str,
        address: str,
    ) -> Response:
        name = checked_open_name(mode, length, style, display_name)
        self.capacity.check()
        return await self._open_table(
            "open",
            TableOpen(mode = mode, length = length, style = style, display_name = name, client = client),
            address = address,
            request_id = request_id,
        )

    async def from_review(
        self,
        *,
        events: list[dict],
        at: int,
        belief: str,
        seat: int,
        style: str,
        names: list[str],
        source_length: str,
        review: str,
        client: str,
        request_id: str,
        address: str,
    ) -> Response:
        check_table_style(len(names), style)
        self.capacity.check()
        return await self._open_table(
            "from_review",
            TableFromReview(
                events = events, at = at, belief = belief, seat = seat, style = style, names = names,
                source_length = source_length,
                review = review, client = client,
            ),
            address = address,
            request_id = request_id,
        )

    async def action(
        self,
        *,
        code: str,
        seat: str,
        action: dict,
        decision_key: str,
        token: str,
        submission: str,
        request_id: str,
    ) -> None:
        await self.commands.submit_move(
            self.store, TableCommand(op = "action", args = TableAction(code = code)),
            token = token, seat = seat, decision_key = decision_key, action = action,
            submission = submission, request_id = request_id,
        )

    async def _authenticate(self, code: str, player_token: str) -> RoomRow:
        room = await asyncio.to_thread(self.store.get, code)
        if room is None:
            raise PlayerError("room_not_found", f"Table {code!r} not found.")
        seat = room.tokens.get(player_token)
        if seat is None:
            raise PlayerError("invalid_token", "That token holds no seat at this table.")
        return room

    async def leave(self, *, code: str, player_token: str, request_id: str) -> Response:
        room = await self._authenticate(code, player_token)
        args = TableLeave(code = room.code, created_at = room.created_at)
        return await self.commands.accept(self.store, TableCommand(op = "leave", args = args), request_id = request_id, code = code)

    async def log(self, *, code: str, player_token: str) -> dict:
        """Where the table's finished game is kept, as its room's header names it once the table has kept it."""

        room = await self._authenticate(code, player_token)
        if "log_id" not in room.header:
            raise PlayerError("log_not_found", "This table's game is not kept.")
        return dict(id = room.header["log_id"])

    async def review_input(self, *, code: str, player_token: str) -> dict:
        room = await self._authenticate(code, player_token)
        if "log_id" not in room.header:
            raise PlayerError("game_not_finished", "The game is not finished yet.")
        data = await asyncio.to_thread(self.logs.read, room.header["log_id"])
        if data is None:
            raise FileNotFoundError(f"Missing game log for room {code}.")
        return dict(log = json.loads(data), **room.header["review_input"])
