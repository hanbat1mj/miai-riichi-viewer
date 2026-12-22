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
"""Action inference in the HTTP process, including predecessor death during a delta."""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import partial
import os
from pathlib import Path
import secrets
import sqlite3
import time
from typing import AsyncContextManager, AsyncIterator, Callable, Protocol

from fastapi import HTTPException
from pydantic import BaseModel

from miai.server.file_io import file_lock as lock_descriptor
from miai.server.action_follow import InvalidInfosetError
from miai.server.database import Database
from miai.server.inference import ActionTasks, ModelLock, Priority
from miai.server.thread_work import run_threaded
from miai.server.seats.tasks import SeatCapacityError, SeatInputError, SeatStaleError, check_decision
from miai.server.seats.admission import CACHE_HOLD_SECONDS, PLAYER_DESCRIPTION
from miai.server.seats.handler import SeatAccess


def pending_players(conn: sqlite3.Connection) -> set[str]:
    """Keep every unanswered operation, including one left across a restart."""
    return {row[0] for row in conn.execute("SELECT seat_id FROM action_pending")}


class ActionHandler(Protocol):
    admission: SeatAccess

    def run(self, call: BaseModel, *, enqueued_at: float, record_id: str) -> dict: ...


class ActionSeats(ActionTasks):
    player_responses: dict[int, dict] = {}
    player_description = PLAYER_DESCRIPTION

    def __init__(
        self,
        *,
        database: Path,
        seat_dir: Path,
        open_handler: Callable[[], AsyncContextManager[ActionHandler]],
        batch_limit: int,
        mint_player: Callable[[], str] = partial(secrets.token_hex, 16),
    ) -> None:
        super().__init__()
        self.database_path, self.seat_dir = database, seat_dir
        self.open_handler, self.mint_player = open_handler, mint_player
        self.batch_limit = batch_limit
        self.player_counts: dict = dict(error = "unavailable")
        self.lock = ModelLock()
        self.handler: ActionHandler | None = None

    @asynccontextmanager
    async def opened(self) -> AsyncIterator[None]:
        async with self.open_handler() as handler:
            self.database = Database(self.database_path)
            try:
                with self.database.connection() as connection:
                    connection.execute("""
                        CREATE TABLE IF NOT EXISTS action_pending(
                            seat_id TEXT PRIMARY KEY, record_id TEXT NOT NULL, operation TEXT NOT NULL
                        )
                    """)
                self.handler = handler
                try:
                    yield
                finally:
                    await self.drain()
                    self.handler = None
            finally:
                self.database.close()

    def open_player(self) -> str:
        return self.mint_player()

    def counts(self) -> dict:
        admission = self.handler.admission
        held = admission.held()
        return dict(capacity = admission.capacity, held = sum(held.values()), held_by_origin = held,
                    external_capacity = admission.external_capacity, caches = admission.caches,
                    cached_by_origin = admission.cached())

    async def sweep(self) -> int:
        try:
            self.player_counts = await run_threaded(self.counts)
        except OSError:
            self.player_counts = dict(error = "unavailable")
        return 0

    async def execute(self, call, record_id: str) -> dict:
        answer = await self.lock.run(Priority.QUERY, self._execute, call, record_id)
        try:
            check_decision(call.seat_id, call.request_id, answer)
        except SeatCapacityError as error:
            raise HTTPException(status_code = 429, detail = str(error),
                                headers = {"Retry-After": str(CACHE_HOLD_SECONDS)}) from error
        except SeatStaleError as error:
            raise HTTPException(status_code = 409, detail = str(error)) from error
        except SeatInputError as error:
            raise InvalidInfosetError(str(error)) from error
        return answer

    def _execute(self, call, record_id: str) -> dict:
        # ModelLock orders calls in this process. Lock the game's seat root across the two
        # HTTP generations so a late predecessor cannot displace a successor's operation.
        if os.name == "nt":
            descriptor = os.open(self.seat_dir / ".action.lock", os.O_RDWR | os.O_CREAT, 0o600)
        else:
            descriptor = os.open(self.seat_dir, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            lock_descriptor(descriptor)
            return self._advance(call, record_id)
        finally:
            os.close(descriptor)

    def _advance(self, call, record_id: str) -> dict:
        # Keep just the unanswered transport operation. Never hold SQLite during
        # inference. Riichi runtime repeats its latest receipt if death followed seat commit.
        with self.database.connection() as connection:
            pending = connection.execute(
                "SELECT record_id, operation FROM action_pending WHERE seat_id = ?", (call.seat_id,)
            ).fetchone()
        if pending is not None:
            previous = type(call).model_validate_json(pending["operation"])
            result = self.handler.run(previous, enqueued_at = time.time(), record_id = pending["record_id"])
            if result.get("refusal") == "capacity":
                return result
        if pending is None or previous.request_id != call.request_id:
            with self.database.connection() as connection:
                connection.execute("INSERT OR REPLACE INTO action_pending VALUES (?, ?, ?)",
                                   (call.seat_id, record_id, call.model_dump_json()))
            result = self.handler.run(call, enqueued_at = time.time(), record_id = record_id)
        with self.database.connection() as connection:
            connection.execute("DELETE FROM action_pending WHERE seat_id = ?", (call.seat_id,))
        return result
