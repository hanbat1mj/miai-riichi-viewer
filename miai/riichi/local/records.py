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
"""Local diagnostics and the observations needed for Action API follow statistics."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
from queue import SimpleQueue
import shutil
import tomllib
from typing import AsyncIterator

from miai.requests.sender import RequestLogSender
from miai.requests.store import day_of
from miai.server.action_follow import QUERY_ROUTES
from miai.server.revision import ROOT

log = logging.getLogger(__name__)


def action_fields(event: dict) -> dict:
    if event["type"] == "tsumo":
        return {"type": "tsumo"}
    keys = ("type", "actor", "pai", "tsumogiri", "consumed")
    if event["type"] == "start_game":
        keys += ("id", "num_players", "aka_flag")
    return {key: event[key] for key in keys if key in event}


def observations(record: dict, request: bytes, response: bytes) -> None:
    """Keep just the plays compared by MjaiHistory, excluding keys, names, deals and options."""
    queries, answers = [], []
    for query, answer in zip(json.loads(request)["queries"], json.loads(response)["answers"], strict = True):
        player = hashlib.sha256(query["player"].encode("utf-8")).hexdigest()
        submitted, received = dict(player = player), dict(player = player)
        if answer.get("action") is not None:
            events = query["input"]["events"]
            submitted["input"] = dict(events = [action_fields(event) for event in events])
            received["action"] = action_fields(answer["action"])
        queries.append(submitted)
        answers.append(received)
    record.update(request = dict(queries = queries), response = dict(answers = answers))


class LocalSender(RequestLogSender):
    query_routes = QUERY_ROUTES

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.records: SimpleQueue[tuple[dict, bytes, bytes] | None] = SimpleQueue()

    def send(self, record: dict, request: bytes = b"", response: bytes = b"") -> None:
        self.records.put((record, request, response))

    def drain(self, root: Path, *, max_bytes: int, free_disk_bytes: int) -> None:
        try:
            used = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        except OSError:
            log.exception("Could not measure local request logs.")
            used = max_bytes
        while (item := self.records.get()) is not None:
            if used >= max_bytes:
                continue
            try:
                line, path = diagnostic(root, free_disk_bytes, *item)
                if used + len(line) > max_bytes:
                    log.warning("Local request log is full.")
                    used = max_bytes
                    continue
                path.parent.mkdir(mode = 0o700, exist_ok = True)
                with open(path, "ab", opener = private_file) as output:
                    output.write(line)
                used += len(line)
            except OSError:
                log.exception("Could not append local request diagnostics.")
            except (ValueError, TypeError, KeyError):
                log.error("Could not encode local request diagnostics.")


def diagnostic(root: Path, free_disk_bytes: int, record: dict, request: bytes, response: bytes) -> tuple[bytes, Path]:
    stream = record["kind"]
    if stream == "app":
        if record["route"] in QUERY_ROUTES:
            stream = "riichi.act"
            record["address"] = "local"
            if request and response and shutil.disk_usage(root).free >= free_disk_bytes:
                observations(record, request, response)
        else:
            stream = "riichi.people"
    line = (json.dumps(record, ensure_ascii = False, allow_nan = False, separators = (",", ":")) + "\n").encode()
    return line, root / day_of(record["t"]) / f"{stream}.jsonl"


def private_file(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


@asynccontextmanager
async def logging_to(root: Path, sender: LocalSender) -> AsyncIterator[None]:
    with (ROOT / 'miai/deploy.toml').open('rb') as stream:
        settings = tomllib.load(stream)['requests']
    root.mkdir(mode = 0o700, parents = True, exist_ok = True)
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(asyncio.to_thread(sender.drain, root, **settings))
        try:
            yield
        finally:
            sender.records.put(None)
