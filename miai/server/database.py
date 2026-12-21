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
"""Shared WAL SQLite handle for a game's single database."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
from weakref import WeakValueDictionary
from pathlib import Path
import sqlite3
import threading
from typing import AsyncIterator, Iterator

_operations: WeakValueDictionary[tuple[Path, str], asyncio.Lock] = WeakValueDictionary()


class Database:
    """One thread-safe WAL SQLite connection to a game's database file.

    Each table in a game's database is owned (schema, invariants and offline
    migrations) by one module that opens its tables through this handle.
    """

    def __init__(self, path: Path) -> None:
        self.path, self.lock = Path(path), threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self.path.parent.mkdir(parents = True, exist_ok = True)
        with self.connection() as database:
            database.execute('PRAGMA journal_mode = WAL')

    @asynccontextmanager
    async def exclusive(self, key: str) -> AsyncIterator[None]:
        """One viewer owns the data directory. Its workers share one event loop."""
        identity = self.path, key
        lock = _operations.setdefault(identity, asyncio.Lock())
        async with lock:
            yield

    def close(self) -> None:
        with self.lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    @contextmanager
    def connection(self, *, timeout: float = 5.) -> Iterator[sqlite3.Connection]:
        with self.lock:
            if self._connection is None:
                database = sqlite3.connect(self.path, timeout = timeout, check_same_thread = False)
                database.row_factory = sqlite3.Row
                database.execute('PRAGMA synchronous = FULL')
                database.execute('PRAGMA foreign_keys = ON')
                # What is deleted is overwritten, not left in the file's free pages.
                database.execute('PRAGMA secure_delete = ON')
                self._connection = database
            else:
                database = self._connection
            database.execute(f'PRAGMA busy_timeout = {max(0, int(timeout * 1000))}')
            with database:
                yield database

    @contextmanager
    def write_transaction(self, *, timeout: float = 5.) -> Iterator[sqlite3.Connection]:
        """Acquire SQLite's RESERVED write lock immediately before any SELECT so multi-process
        check-then-write fences (leases, seat admission) serialize cleanly."""
        with self.connection(timeout = timeout) as database:
            if not database.in_transaction:
                database.execute('BEGIN IMMEDIATE')
            yield database

    @contextmanager
    def read_transaction(self, *, timeout: float = 30.0) -> Iterator[sqlite3.Connection]:
        """Open a single SQLite read snapshot (``BEGIN``) so multiple SELECTs observe one consistent commit."""
        with self.connection(timeout = timeout) as database:
            started = not database.in_transaction
            if started:
                database.execute('BEGIN')
            try:
                yield database
            finally:
                if started and database.in_transaction:
                    database.rollback()
