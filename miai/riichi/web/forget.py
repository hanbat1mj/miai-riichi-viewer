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
"""What the public web edition's server forgets. A review belongs to the browser that asked for it: the server computes
it, hands it over with a sealed copy of the whole payload, and deletes everything the game left here soon after.

What needs the payload again (a simulation, a table from a frame, an edit, another model) gets it back from the browser.
The seal is this server's own, so what comes back is what was handed out, byte for byte, under the same id.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

from fastapi import FastAPI, Request, Response

from miai.riichi.prepare_inputs import PrepareInputs
from miai.riichi.review_store import FORMAT, REVIEW_ID, ReviewStore
from miai.riichi.broker_game import RIICHI
from miai.server.broker.jobs import JobTable
from miai.server.errors import PlayerError
from miai.server.file_io import publish

log = logging.getLogger("miai.riichi.web")

KEEP_SECONDS = 600
SWEEP_SECONDS = 60
SEAL_BYTES = 32


class Seal:
    """The key stays in the data directory. Without it, copies already handed out open in their browser and no longer here."""

    def __init__(self, path: Path) -> None:
        if not path.exists():
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(secrets.token_bytes(32))
        self.key = path.read_bytes()

    def of(self, id: str, data: bytes) -> bytes:
        return hmac.new(self.key, f"{FORMAT}:{id}:".encode() + data, hashlib.sha256).digest()


def install_copies(app: FastAPI, seal: Seal, store: ReviewStore) -> None:
    def copied(id: str) -> bytes:
        gateway = app.state.gateway
        result, _ = gateway.reviews.completed(id, now = gateway.clock())
        data = store.path(result).read_bytes()
        return seal.of(id, data) + data

    def restore(id: str, body: bytes) -> None:
        mark, data = body[:SEAL_BYTES], body[SEAL_BYTES:]
        if REVIEW_ID.fullmatch(id) is None or not hmac.compare_digest(mark, seal.of(id, data)):
            raise PlayerError("review_not_found", "Not a copy this server handed out.")
        path = store.path(id)
        with store.locked():
            if path.is_file():
                os.utime(path)
                return
            with tempfile.NamedTemporaryFile(dir = path.parent, prefix = path.name, suffix = ".partial", delete = False) as handle:
                partial = Path(handle.name)
                handle.write(data)
            try:
                publish(partial, path)
            finally:
                partial.unlink(missing_ok = True)

    # Bytes between this server and its own page, outside the typed contract the page shares with the author's site.
    @app.get("/api/reviews/{id}/copy", include_in_schema = False)
    async def copy(id: str) -> Response:
        return Response(await asyncio.to_thread(copied, id), media_type = "application/octet-stream",
                        headers = {"Cache-Control": "no-store"})

    @app.post("/api/reviews/{id}/copy", include_in_schema = False, status_code = 204)
    async def back(id: str, request: Request) -> Response:
        await asyncio.to_thread(restore, id, await request.body())
        return Response(status_code = 204)


class Forgetting:
    """Deletes what a finished request left: reviews and their index, prepared inputs, games read from links or played
    at a table, refused jobs and the answers of one-way commands. A table itself ends after its own idle time."""

    def __init__(self, config: dict, *, keep_seconds: float = KEEP_SECONDS) -> None:
        self.keep = keep_seconds
        days = keep_seconds / 86400
        self.jobs = JobTable(config["database"])
        self.store = ReviewStore(Path(config["review_dir"]), keep_days = days, index_days = days)
        self.inputs = PrepareInputs(self.store, self.jobs, schemas = RIICHI.schemas)
        self.games = Path(config["game_log_dir"])
        # Answers carry no time of their own: the first sweep that meets one starts its clock.
        self.answers: dict[str, float] = {}
        self.stopped = threading.Event()

    def sweep(self, now: float) -> None:
        old = now - self.keep
        self.store.sweep(self.jobs, now = now)
        with self.jobs.database.write_transaction() as conn:
            conn.execute("DELETE FROM jobs WHERE state = 'failed' AND finished_at < ?", (old,))
            conn.execute("DELETE FROM game_sources WHERE kept_at < ?", (old,))
            held = {row["message_id"] for row in conn.execute("SELECT message_id FROM command_results")}
            self.answers = {id: self.answers.get(id, now) for id in held}
            for id in [id for id, seen in self.answers.items() if seen < old]:
                conn.execute("DELETE FROM command_results WHERE message_id = ?", (id,))
                conn.execute("DELETE FROM command_receipts WHERE message_id = ?", (id,))
                del self.answers[id]
            playing = {json.loads(row["header_json"]).get("log_id") for row in conn.execute("SELECT header_json FROM rooms")}
        self.inputs.sweep()
        # A source's row goes a sweep before its record, so no reader is sent to a file that is gone.
        for path in [*self.games.glob("*.json"), *self.games.glob("records/*")]:
            if path.stem not in playing and path.stat().st_mtime < old - SWEEP_SECONDS:
                path.unlink(missing_ok = True)
        with self.jobs.connection() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def run(self) -> None:
        # Whatever an earlier release deleted without overwriting goes here.
        with self.jobs.connection() as conn:
            conn.execute("VACUUM")
        while not self.stopped.wait(SWEEP_SECONDS):
            try:
                self.sweep(time.time())
            except Exception:  # noqa: BLE001 - the next minute tries again
                log.exception("What visitors left could not be deleted")

    def __enter__(self) -> Forgetting:
        self.thread = threading.Thread(target = self.run, name = "forgetting", daemon = True)
        self.thread.start()
        return self

    def __exit__(self, *error) -> None:
        self.stopped.set()
        self.thread.join()
        self.jobs.close()


__all__ = ["Forgetting", "KEEP_SECONDS", "Seal", "install_copies"]
