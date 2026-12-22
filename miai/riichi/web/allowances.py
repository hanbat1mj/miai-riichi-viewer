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
"""What one visitor may ask for in a rolling day, kept with the jobs it admits.

The gate (gate.py) names each visitor by a digest of its address that changes every day and passes it on as
``x-visitor``; nothing else names a visitor here. Each visitor has a day of reviews (a simulation is one too) and a day
of editor analyses. Asking again for a job the visitor has asked for within its day takes nothing more, and a job that
is refused takes nothing at all, since the count is written in the job's own transaction.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Callable

from fastapi import Request

from miai.riichi.admission import Ask, Asker, Entry
from miai.riichi.local.analysis import DesktopAdmission
from miai.server.broker.jobs import JobTable
from miai.server.database import Database
from miai.server.errors import PlayerError

DAY_SECONDS = 86400
NOBODY = "unnamed"  # a request that did not come through the gate


class WebAdmission(DesktopAdmission):
    """The desktop's admission, with a day's allowances for each visitor."""

    def __init__(self, database: Database, *, reviews: int, edits: int, clock: Callable[[], float] = time.time) -> None:
        self.limits = {Ask.REVIEW: reviews, Ask.EDIT: edits}
        self.clock = clock
        with database.write_transaction() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS visitor_asks(
                visitor TEXT NOT NULL, ask TEXT NOT NULL, id TEXT NOT NULL, asked REAL NOT NULL,
                PRIMARY KEY(visitor, ask, id))""")
            conn.execute("CREATE INDEX IF NOT EXISTS visitor_asks_expiry ON visitor_asks(asked)")

    def address(self, request: Request) -> str:
        return request.headers.get("x-visitor") or NOBODY

    def enter_in(self, conn: sqlite3.Connection, jobs: JobTable, entry: Entry, asker: Asker) -> int | None:
        limit = self.limits.get(asker.ask)
        if limit is not None:
            self.count_in(conn, asker.address, asker.ask, entry.id, limit)
        return super().enter_in(conn, jobs, entry, asker)

    def count_in(self, conn: sqlite3.Connection, visitor: str, ask: Ask, id: str, limit: int) -> None:
        now = self.clock()
        conn.execute("DELETE FROM visitor_asks WHERE asked < ?", (now - DAY_SECONDS,))
        if conn.execute("SELECT 1 FROM visitor_asks WHERE visitor = ? AND ask = ? AND id = ?",
                        (visitor, ask.value, id)).fetchone() is not None:
            return
        count, = conn.execute("SELECT COUNT(*) FROM visitor_asks WHERE visitor = ? AND ask = ?",
                              (visitor, ask.value)).fetchone()
        if count >= limit:
            raise PlayerError("review_limit", f"This visitor has used its day's {ask.value}s.")
        conn.execute("INSERT INTO visitor_asks(visitor, ask, id, asked) VALUES (?, ?, ?, ?)", (visitor, ask.value, id, now))


__all__ = ["DAY_SECONDS", "WebAdmission"]
