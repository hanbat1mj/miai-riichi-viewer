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
"""Read a Mahjong Soul link on request. Only the game and the selected seat come back to the local form."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from threading import Event
import time
from typing import get_args
from urllib.parse import urlencode, urlsplit

import altcha
import httpx
from fastapi import FastAPI, Header, Response
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError

from miai.riichi.game_logs import GameLogs, READ_LINK
from miai.riichi.review_requests import MAJSOUL, MAJSOUL_SHARE_HOST, LogOrigins, majsoul_paipu
from miai.server.broker.commands import RECEIPT_CHECKED_AT, Receipt, digest
from miai.server.database import Database
from miai.server.errors import AnalysisRefusal, PlayerError
from miai.server.thread_work import finish_on_cancel, run_threaded
from miai.server.wire import ErrorEnvelope

ORIGIN = "https://riichi.miai.moe"
RETRY_SECONDS = 1
OUTAGE_SECONDS = 30
DELIVERY = "X-Miai-Local-Delivery"
ERROR = TypeAdapter(ErrorEnvelope)
RECEIPT = TypeAdapter(Receipt)


@dataclass(frozen = True)
class PendingRead:
    receipt: str
    expires_at: int


class PendingReads:
    """The private site receipt for an unfinished import, keyed by the entire share including its seat."""

    def __init__(self, database: Database) -> None:
        self.database = database
        with database.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS desktop_link_receipts (
                link_digest BLOB PRIMARY KEY, receipt TEXT NOT NULL, expires_at INTEGER NOT NULL)""")

    def lookup(self, key: bytes) -> PendingRead | None:
        with self.database.connection() as conn:
            row = conn.execute("SELECT receipt, expires_at FROM desktop_link_receipts WHERE link_digest = ?",
                               (key,)).fetchone()
            return None if row is None else PendingRead(*row)

    def save(self, key: bytes, read: PendingRead) -> None:
        with self.database.write_transaction() as conn:
            conn.execute("INSERT INTO desktop_link_receipts VALUES (?, ?, ?)", (key, read.receipt, read.expires_at))

    def release(self, key: bytes, receipt: str) -> None:
        # Another window might already have finished this read and started a new one.
        with self.database.write_transaction() as conn:
            conn.execute("DELETE FROM desktop_link_receipts WHERE link_digest = ? AND receipt = ?", (key, receipt))

    def received(self, delivery: str) -> None:
        key, _, tag = delivery.partition(".")
        with self.database.connection() as conn:
            row = conn.execute("SELECT link_digest, receipt FROM desktop_link_receipts WHERE hex(link_digest) = ?",
                               (key.upper(),)).fetchone()
        if row is not None and digest(row[1]).hex() == tag:
            self.release(*row)


def install_delivery(app: FastAPI, pending: PendingReads) -> None:
    """Only the desktop shell reports successful delivery, over the local listener."""
    @app.post("/desktop/received", status_code = 204)
    def received(delivery: str = Header(alias = DELIVERY)) -> Response:
        pending.received(delivery)
        return Response(status_code = 204)


def check(response: httpx.Response) -> None:
    if not response.is_success:
        detail = ERROR.validate_json(response.content)["detail"]
        raise PlayerError(detail["code"], detail["message"])


def handover(response: httpx.Response) -> bool:
    return response.status_code == 503 and response.headers.get("x-miai-retry") == "handover"


async def post(client: httpx.AsyncClient, path: str, body: dict, headers: dict, reader: asyncio.Task) -> httpx.Response:
    """The site's admission seal refuses a POST before forwarding it. Only that reply authorizes another attempt."""
    deadline = None
    while not reader.cancelling():
        response = await client.post(path, json = body, headers = headers)
        delay = response.headers.get("retry-after", "")
        if not handover(response) or not delay.isdecimal():
            return response
        now = time.monotonic()
        if deadline is None:
            deadline = now + OUTAGE_SECONDS
        seconds = max(RETRY_SECONDS, int(delay))
        if now + seconds >= deadline:
            break
        await asyncio.sleep(seconds)
    raise PlayerError("log_fetch_busy", "The game record service is unavailable.")


def retry_receipt(response: httpx.Response) -> bool:
    if handover(response):
        return True
    if response.status_code not in (502, 503, 504) or "x-miai-protocol" in response.headers:
        return False
    # A proxy can lose a read during a switch. A structured refusal is still the site's final answer.
    try:
        ERROR.validate_json(response.content)
    except ValidationError:
        return True
    return False


def unknown_receipt(response: httpx.Response) -> bool:
    return response.status_code == 404 and ERROR.validate_json(response.content)["detail"]["code"] == "invalid_request"


def awaiting_admission(response: httpx.Response, read: PendingRead) -> bool:
    # A lost POST can commit after an early lookup. Only the site's clock, observed
    # while admission was excluded, can establish that this receipt can no longer arrive.
    return unknown_receipt(response) and int(response.headers[RECEIPT_CHECKED_AT]) <= read.expires_at


async def result(client: httpx.AsyncClient, read: PendingRead) -> httpx.Response:
    """Across a server handover retry only the read, never the submission."""
    unavailable = None
    while True:
        try:
            response = await client.get("/api/commands", headers = {"X-Miai-Receipt": read.receipt})
        except httpx.TransportError:
            response = None
        if response is None or retry_receipt(response) or awaiting_admission(response, read):
            now = time.monotonic()
            if unavailable is None:
                unavailable = now
            if now - unavailable >= OUTAGE_SECONDS:
                raise PlayerError("log_fetch_busy", "The game record service is unavailable.")
            await asyncio.sleep(RETRY_SECONDS)
            continue
        if response.status_code != 202:
            return response
        unavailable = None
        await asyncio.sleep(.1)


async def check_read(response: httpx.Response, pending: PendingReads, key: bytes, token: str) -> None:
    try:
        check(response)
    except PlayerError as error:
        # Only a completed receipt lookup can distinguish a durable worker failure from a site error.
        checked = RECEIPT_CHECKED_AT in response.headers
        failed = checked and response.status_code == 500 and error.code == "internal_error"
        unknown = checked and response.status_code == 404 and error.code == "invalid_request"
        if failed or unknown or error.code in get_args(AnalysisRefusal):
            await run_threaded(pending.release, key, token)
        if failed:
            raise PlayerError("log_fetch_failed", "Could not read the game record.") from error
        raise


async def solve(challenge: altcha.Challenge) -> altcha.Solution:
    """Cancel at the next ALTCHA derivation when the window stops reading."""
    stopped = Event()

    def derive(parameters: altcha.ChallengeParameters, salt: bytes, password: bytes) -> bytes:
        if stopped.is_set():
            raise asyncio.CancelledError
        return altcha.derive_key_pbkdf2(parameters, salt, password)

    try:
        solution = await asyncio.to_thread(altcha.solve_challenge, challenge, derive)
    except asyncio.CancelledError:
        stopped.set()
        raise
    if solution is None:
        raise PlayerError("human_check_failed", "The link check did not complete.")
    return solution


async def begin(client: httpx.AsyncClient, pending: PendingReads, link: str,
                key: bytes) -> tuple[PendingRead, httpx.Response | None]:
    """Save the signed receipt before sending. Other windows and later sessions only look up that read."""
    async with pending.database.exclusive("link:" + key.hex()):
        existing = await asyncio.to_thread(pending.lookup, key)
        if existing is not None:
            return existing, None
        body = {"link": link}
        reader = asyncio.current_task()
        offered = await post(client, "/api/logs/challenge", body, {}, reader)
        check(offered)
        challenge = altcha.Challenge.from_dict(offered.json())
        token = RECEIPT.validate_python(challenge.parameters.data)["receipt"]
        if challenge.parameters.expires_at is None:
            raise ValueError("Missing link check expiry.")
        read = PendingRead(token, challenge.parameters.expires_at)
        solution = await solve(challenge)
        proof = altcha.Payload(challenge, solution).to_base64()

        try:
            await run_threaded(pending.save, key, read)
        except asyncio.CancelledError:
            # The HTTP submission has not started. No other window can use this entry yet.
            await run_threaded(pending.release, key, token)
            raise

        async def submit() -> httpx.Response | None:
            try:
                response = await post(client, "/api/logs", body, {"X-Human-Check": f"altcha {proof}"}, reader)
            except PlayerError:
                # Cancelled before sending or still sealed. No attempt reached the site.
                await run_threaded(pending.release, key, token)
                raise
            except httpx.TransportError:
                return None
            if retry_receipt(response):
                return None
            # The proof may have been consumed by another delivery of this POST.
            # Reconcile after releasing the local lock so a disconnect can stop polling.
            if response.status_code == 403:
                return response
            await check_read(response, pending, key, token)
            if response.status_code != 202:
                return response
            if RECEIPT.validate_json(response.content)["receipt"] != token:
                raise ValueError("The site acknowledged a different read.")
            return None

        return read, await finish_on_cancel(asyncio.create_task(submit()))


async def read_link(link: str, *, pending: PendingReads, logs: GameLogs, origins: LogOrigins) -> JSONResponse:
    # Each regional client shares the same opaque paipu, including the viewing seat.
    query = urlencode({"paipu": majsoul_paipu(urlsplit(link))})
    link = f"https://{MAJSOUL_SHARE_HOST}/1/?{query}"
    key = digest(link)
    try:
        async with httpx.AsyncClient(base_url = ORIGIN) as client:
            read, response = await begin(client, pending, link, key)
            if response is None or response.status_code == 403:
                observed = await result(client, read)
                # Preserve the proof refusal only if the site established that no read was admitted.
                if response is None or not unknown_receipt(observed):
                    response = observed
                await check_read(response, pending, key, read.receipt)
            answer = READ_LINK.validate_json(response.content)
    except PlayerError:
        raise
    except (httpx.HTTPError, KeyError, AttributeError, TypeError, ValueError) as error:
        raise PlayerError("log_fetch_failed", "Could not read the game record.") from error

    await run_threaded(logs.keep_link, answer, MAJSOUL, origins)
    # A disconnected transport can silently drop even a successful ASGI send.
    # Keep the original site token private and retain it until the window takes the result.
    return JSONResponse(answer, headers = {DELIVERY: f"{key.hex()}.{digest(read.receipt).hex()}"})
