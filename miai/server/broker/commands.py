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
"""One-way commands. A private page receipt names a durable outcome, never a worker."""

from __future__ import annotations

import asyncio
import hashlib
import json
from secrets import token_urlsafe
import sqlite3
import time
from typing_extensions import TypedDict

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse

from miai.server.broker.client import Publisher
from miai.server.broker.messages import Message, MessagePriority
from miai.server.broker.outbox import Outbox
from miai.server.database import Database
from miai.server.errors import PlayerError, error_envelope
from miai.server.protocol import PageRouter
from miai.server.thread_work import run_threaded

RECEIPT_CHECKED_AT = "X-Miai-Receipt-Checked-At"


class Receipt(TypedDict):
    receipt: str


class CommandError(PlayerError):
    def __init__(self, error: PlayerError, status_code: int, headers: dict | None) -> None:
        super().__init__(error.code, error.message)
        self.fault = error.fault
        self.status_code, self.headers = status_code, headers


def new_receipt() -> str:
    return token_urlsafe(32)


def pending(token: str) -> JSONResponse:
    return JSONResponse(Receipt(receipt = token), status_code = 202, headers = {"Cache-Control": "no-store"})


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def receipt_operation(token: str) -> str:
    return "receipt:" + digest(token).hex()


class Commands:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.outbox = Outbox(db)
        with db.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS command_results (
                message_id TEXT PRIMARY KEY, answer BLOB NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS command_receipts (
                digest BLOB PRIMARY KEY, message_id TEXT NOT NULL)""")

    def result(self, message_id: str) -> dict | None:
        with self.db.connection() as conn:
            return self.result_in(conn, message_id)

    @staticmethod
    def result_in(conn: sqlite3.Connection, message_id: str) -> dict | None:
        row = conn.execute("SELECT answer FROM command_results WHERE message_id = ?", (message_id,)).fetchone()
        return None if row is None else json.loads(row[0])

    @staticmethod
    def finish_in(conn: sqlite3.Connection, message_id: str, answer: dict) -> dict:
        """Also usable in the transaction that changes the room."""
        data = json.dumps(answer, allow_nan = False, ensure_ascii = False, separators = (',', ':')).encode()
        inserted = conn.execute("""INSERT INTO command_results VALUES (?, ?)
            ON CONFLICT(message_id) DO NOTHING""", (message_id, data))
        if inserted.rowcount:
            return answer
        return json.loads(conn.execute("SELECT answer FROM command_results WHERE message_id = ?", (message_id,)).fetchone()[0])

    def finish(self, message_id: str, answer: dict) -> dict:
        with self.db.write_transaction() as conn:
            return self.finish_in(conn, message_id, answer)

    def accept_in(self, conn: sqlite3.Connection, queue: str, message: Message, *, token: str) -> str:
        conn.execute("INSERT INTO command_receipts VALUES (?, ?)", (digest(token), message.message_id))
        self.outbox.stage_in(conn, "edge", queue, message, priority = MessagePriority.NORMAL, due_at = 0.)
        return token

    def stage(self, queue: str, message: Message) -> str:
        with self.db.write_transaction() as conn:
            return self.accept_in(conn, queue, message, token = new_receipt())

    async def submit(self, client: Publisher, queue: str, message: Message) -> None:
        row = await asyncio.to_thread(self.outbox.stage, "edge", queue, message,
                                      priority = MessagePriority.NORMAL, due_at = 0.)
        await self.outbox.dispatch(client, row)

    def accepted(self, token: str) -> JSONResponse:
        """After commit, wake the gateway sender and return the durable receipt."""
        self.outbox.wake.set()
        return pending(token)

    async def accept(self, queue: str, message: Message) -> JSONResponse:
        return self.accepted(await run_threaded(self.stage, queue, message))

    def read(self, token: str) -> JSONResponse:
        with self.db.connection() as conn:
            row = conn.execute("""SELECT answer FROM command_receipts
                LEFT JOIN command_results USING(message_id) WHERE digest = ?""", (digest(token),)).fetchone()
        headers = {"Cache-Control": "no-store"}
        if row is None:
            return JSONResponse(error_envelope("invalid_request", "Unknown receipt."), status_code = 404, headers = headers)
        if row[0] is None:
            return pending(token)
        answer = json.loads(row[0])
        if 'failure' not in answer:
            return JSONResponse(answer, headers = headers)
        failure = answer['failure']
        if 'message' not in failure:
            return JSONResponse(error_envelope("internal_error", "The operation failed. Try again."),
                                status_code = 500, headers = headers)
        if 'status_code' in failure:
            headers.update(failure['headers'] or {})
            status = failure['status_code']
        else:
            status = 400
        return JSONResponse(error_envelope(failure['code'], failure['message']), status_code = status, headers = headers)

    async def observe(self, token: str) -> JSONResponse:
        checked = int(time.time())
        response = await asyncio.to_thread(self.read, token)
        if response.status_code == 404:
            # An external client can have a receipt before admission commits. Timestamp
            # the absence under the same lock as admission, before reading its snapshot.
            async with self.db.exclusive(receipt_operation(token)):
                checked = int(time.time())
                response = await asyncio.to_thread(self.read, token)
        response.headers[RECEIPT_CHECKED_AT] = str(checked)
        return response


def install_commands(app: FastAPI, commands: Commands) -> None:
    page = PageRouter()

    @page.get("/api/commands", response_model = dict, responses = {202: {"model": Receipt}})
    async def result(x_miai_receipt: str = Header()) -> JSONResponse:
        return await commands.observe(x_miai_receipt)

    app.include_router(page)
