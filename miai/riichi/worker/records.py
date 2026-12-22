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
"""Fetch user-requested Tenhou records and retain the original source and parsed game."""

from __future__ import annotations

from collections import Counter
from functools import partial
import time
from typing import Callable, cast

from miai.riichi.game_logs import GameLogs, GameSources, SITE_TITLES
from miai.riichi.messages import Kind, LogsFetch
from miai.riichi.review_requests import TENHOU
from miai.riichi.tenhou import LOG_ID, TenhouLink
from miai.riichi.worker.record_reads import RecordReads
from miai.riichi.worker.tenhou_mjlog import read_mjlog
from miai.server.broker.messages import Message
from miai.server.broker.schemas import PROBE
from miai.server.broker.worker import CommandHandler, Handler, PROBE_HANDLER, Worker
from miai.server.errors import PlayerError

FETCH = "riichi.fetch.v2"


class TenhouRecords(RecordReads):
    def __init__(self, *, fetch_tenhou: Callable[[TenhouLink], bytes], sources: GameSources,
                 logs: GameLogs, state: dict) -> None:
        super().__init__(sources, logs)
        self.fetch_tenhou, self.state = fetch_tenhou, state
        self.counts = {TENHOU: Counter()}

    def note(self, site: str, cause: str | None) -> None:
        with self.lock:
            self.counts[site]["ok" if cause is None else cause] += 1
            self.slots.note(site + "." + ("ok" if cause is None else cause), at = time.time())

    def snapshot(self) -> dict:
        return dict(self.read_snapshot(), health = {site: dict(counts) for site, counts in self.counts.items()},
                    slots = self.slots.snapshot())

    def record_state(self) -> None:
        with self.lock:
            self.state["fetch"] = self.snapshot()

    def tenhou_record(self, link: TenhouLink) -> bytes:
        try:
            record = self.fetch_tenhou(link)
        except PlayerError as error:
            if error.code == "log_fetch_failed":
                self.note(TENHOU, error.code)
            raise
        self.note(TENHOU, None)
        return record

    def fetch(self, message: Message, canonical: str) -> dict:
        try:
            return self.keep_read(message)
        finally:
            self.record_state()

    def read_game(self, message: Message) -> dict:
        body = cast(LogsFetch, message.body)
        if body.source != TENHOU:
            raise PlayerError("link_unrecognized", "Only Tenhou links can be read here.")
        link = TenhouLink(**body.link)
        if (type(link.log_id) is not str or LOG_ID.fullmatch(link.log_id) is None
                or link.seat is not None and (type(link.seat) is not int or link.seat not in range(4))):
            raise ValueError("Invalid server-parsed Tenhou link.")
        record = self.sources.obtain(TENHOU, link.log_id, partial(self.tenhou_record, link))
        game_log = {"title": [SITE_TITLES[TENHOU], link.log_id], **read_mjlog(record, link.log_id)}
        return dict(log = game_log, seat = link.seat)

    def handlers(self) -> dict[Kind, Handler]:
        return {Kind.FETCH: CommandHandler(self.fetch, self.commands), PROBE: PROBE_HANDLER}


def fetch_worker(runtime, client, worker_id: str, fetches: TenhouRecords) -> Worker:
    game = runtime.games["riichi"]

    def warmed() -> None:
        # Load rule imports before advertising fetch capacity.
        import riichi_runtime.game.tenhou6  # noqa: F401

    pool = client.topology.pools["fetch"]
    return Worker(client, "fetch", worker_id, jobs = game.jobs, faults = game.faults,
                  handlers = {queue: fetches.handlers() for queue in pool.queues}, warm_up = warmed,
                  identity = "fetch", state = fetches.state, schemas = runtime.schemas)
