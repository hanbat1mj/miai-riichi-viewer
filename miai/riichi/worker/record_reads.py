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
"""Keep fetched games and account for each completed or refused read by source."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from threading import Lock
from typing import cast

from miai.riichi.game_logs import GameLogs, GameSources
from miai.riichi.messages import LogsFetch
from miai.riichi.review_requests import LogOrigins, refused
from miai.server.broker.commands import CommandError, Commands
from miai.server.broker.messages import Message
from miai.server.errors import PlayerError
from miai.server.slots import SlotCounters


class RecordReads(ABC):
    def __init__(self, sources: GameSources, logs: GameLogs) -> None:
        self.sources, self.logs = sources, logs
        self.commands = Commands(sources.database)
        self.origins = LogOrigins(sources.database)
        self.lock = Lock()
        self.read = Counter()
        self.refused = Counter()
        self.slots = SlotCounters()

    @abstractmethod
    def read_game(self, message: Message) -> dict: ...

    def keep_read(self, message: Message) -> dict:
        body = cast(LogsFetch, message.body)
        try:
            return self.logs.keep_fetched_link(self.read_game(message), body.source, self.origins,
                                               read = self.read, lock = self.lock)
        except PlayerError as error:
            with self.lock:
                self.refused[(error.code, body.source)] += 1
            response = refused(error)
            raise CommandError(error, response.status_code, response.headers) from error

    def read_snapshot(self) -> dict:
        """Called with the reader lock held alongside the source's own observations."""
        return dict(read = dict(self.read), refused = [
            dict(code = code, site = site, count = count) for (code, site), count in self.refused.most_common()])
