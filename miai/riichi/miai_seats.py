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
"""Account for live table seats until both their rooms and pending operations finish."""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
import sqlite3
from typing import Literal

from miai.riichi.game_book import ROOM_PLAYERS
from miai.riichi.seat_tasks import SEAT_POOLS
from miai.riichi.seat_identity import room_seat_ids_in
from miai.server.errors import PlayerError
from miai.server.room_store import RoomStore
from miai.server.seats.turns import Decisions

log = logging.getLogger("miai.riichi.server")


def seat_budget(config: dict, models: dict) -> dict:
    """The local server owns one Action handler and one consumer per seat pool."""
    sizes = [model.seat_bytes for model in models.values()]
    return dict(budget_mb = config['seat_dir_mb'], state_nbytes = max(size.state_bytes for size in sizes),
                cache_nbytes = max(size.cache_bytes for size in sizes), cache_seats = config['cache_seats'],
                processes = 1 + len(SEAT_POOLS), extra_calls = 0)


def table_promises_in(conn: sqlite3.Connection) -> dict[str, tuple[str | None, int]]:
    """Promises end with the room. Storage is charged separately at admission."""
    rooms = RoomStore.creations_in(conn, game = "riichi", states = ("active", "closed"))
    return {code: (creation, ROOM_PLAYERS[meta["mode"]] - 1) for code, (creation, meta, _) in rooms.items()}


def promised_table_seats(store: RoomStore) -> int:
    with store.db.connection() as conn:
        return sum(count for _, count in table_promises_in(conn).values())


def committed_table_ids_in(conn: sqlite3.Connection) -> set[str]:
    """A close may still be pending after its room disappears."""
    return room_seat_ids_in(conn) | Decisions.unsettled_seats_in(conn)


class MiaiSeats(ABC):
    """Check the table budget before accepting a request and again in the room transaction."""

    def __init__(self, *, capacity: int) -> None:
        self.capacity = capacity
        self.refused = 0

    def check(self, kind: Literal["table"], requested: int, *, tables: int) -> None:
        self._require(kind, requested, available = self.capacity - tables)

    @abstractmethod
    def admit_in(self, conn: sqlite3.Connection, kind: Literal["table"], requested: int) -> None:
        """Include stored seats while the write transaction fences room changes and decision receipts."""

    def _require(self, kind: str, requested: int, *, available: int) -> None:
        if requested > available:
            self.refused += 1
            log.warning("Refused %d %s seats with %d available (capacity %d).", requested, kind, available, self.capacity)
            raise PlayerError("tables_full", "Every Miai seat is taken for now.")
