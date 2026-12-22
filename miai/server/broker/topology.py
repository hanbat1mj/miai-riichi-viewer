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
"""The local queues and the workers that consume them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import tomllib
from typing import get_args

from miai.server.broker.settings import NAME, arguments, check_pool_consumption, check_queue_list, check_queue_owners, named
from miai.server.errors import PlayerErrorCode
from miai.requests.fields import FAULT_FUNCTIONS

TOPOLOGY_PATH = Path(__file__).resolve().parents[2] / "broker.toml"


def integer(name: str, value: object) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen = True)
class QueueSettings:
    game: str
    fault_code: str
    application_limit: int
    wire_limit: int
    watchdog_floor: int
    admission_limit: int | None = None

    def __post_init__(self) -> None:
        if type(self.game) is not str or re.fullmatch(r"[a-z][a-z0-9]*", self.game) is None:
            raise ValueError("A queue's game contains lowercase letters and digits.")
        if type(self.fault_code) is not str or self.fault_code not in {*get_args(PlayerErrorCode), *FAULT_FUNCTIONS}:
            raise ValueError("A queue fault code must be a declared player error code.")
        if self.admission_limit is not None:
            integer("admission_limit", self.admission_limit)
        for name in ("application_limit", "wire_limit", "watchdog_floor"):
            integer(name, getattr(self, name))
        if self.application_limit >= self.wire_limit:
            raise ValueError('Application and delivery limits must be strictly increasing.')


@dataclass(frozen = True)
class PoolSettings:
    queues: list[str]
    prefetch: int
    slots: int
    threads: int
    shared_slots: bool = False

    def __post_init__(self) -> None:
        check_queue_list(self.queues)
        for name in ("prefetch", "slots", "threads"):
            integer(name, getattr(self, name))
        check_pool_consumption(self.queues, prefetch = self.prefetch, slots = self.slots, shared_slots = self.shared_slots)


@dataclass(frozen = True)
class Topology:
    queues: dict[str, QueueSettings]
    pools: dict[str, PoolSettings]

    def __post_init__(self) -> None:
        for name, cls in (("queues", QueueSettings), ("pools", PoolSettings)):
            values = getattr(self, name)
            if type(values) is not dict or any(type(value) is not cls for value in values.values()):
                raise ValueError(f"Topology {name} must contain validated settings.")
        names = [*self.queues, *self.pools]
        if any(type(name) is not str or NAME.fullmatch(name) is None for name in names):
            raise ValueError("Broker configuration names contain only lowercase letters, digits, dots and hyphens.")
        for name, queue in self.queues.items():
            if not name.startswith(queue.game + "."):
                raise ValueError("A game queue must belong to its configured game's namespace.")
        check_queue_owners(self.queues, self.pools)

    @classmethod
    def parse(cls, value: object) -> Topology:
        data = arguments(cls, value)
        return cls(named(QueueSettings, data["queues"]), named(PoolSettings, data["pools"]))

    @classmethod
    def load(cls, path: Path = TOPOLOGY_PATH) -> Topology:
        with path.open("rb") as source:
            return cls.parse(tomllib.load(source))
