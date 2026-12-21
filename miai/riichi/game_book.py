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
"""live-table constants, memory check, and append-only game ledger (``games.log``)."""

from __future__ import annotations

from collections.abc import Iterator
import json
import os
from pathlib import Path

from miai.riichi.modes import BOT_IDS
from miai.server.game_log import append_line, read_lines

ROOM_PLAYERS = {"1h-2b": 3, "1h-3b": 4}
ROOM_MODES = {players: mode for mode, players in ROOM_PLAYERS.items()}
NAME_LENGTH = 16
STYLE_NAMES = {mode: f"Miai {bot}" for mode, bot in BOT_IDS.items()}
IDLE_AT_SWITCH = "idle_at_switch"


class GameBook:
    """Every table opened, every game finished in full and every game its table closed unfinished, one JSON line
    each. Stays on disk as an append-only ledger read by the operator ``/api/stats`` dashboard."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def add(self, line: dict) -> None:
        self.path.parent.mkdir(parents = True, exist_ok = True)
        append_line(self.path, json.dumps(line) + "\n")

    def _records(self) -> Iterator[dict]:
        if not self.path.is_file():
            return
        for line in read_lines(self.path):
            if not line:
                continue
            record = json.loads(line)
            if record["kind"] == "finished" and "players" not in record:
                raise KeyError("players")
            yield record

    def closed(self) -> set[tuple[str, float]]:
        """The tables whose game already has its closing line, finished or abandoned, by code and opening time."""

        return {(line["code"], line["opened"]) for line in self._records() if line["kind"] in ("finished", "abandoned")}

    def read(self) -> list[dict]:
        records = list(self._records())
        for record in records:
            if "length" not in record:
                east, single = record.pop("east"), record.pop("single", False)
                record["length"] = "single" if single else "east" if east else "south"
        return records


def available_mb() -> int:
    """The memory the machine can still give, as Linux's MemAvailable counts it, in MB."""

    if os.name == "nt" or not Path("/proc/meminfo").exists():
        import psutil
        return psutil.virtual_memory().available // 2**20
    for line in Path("/proc/meminfo").read_text(encoding = "ascii").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise RuntimeError("/proc/meminfo has no MemAvailable line.")


__all__ = [
    "GameBook",
    "IDLE_AT_SWITCH",
    "ROOM_PLAYERS",
    "NAME_LENGTH",
    "ROOM_MODES",
    "STYLE_NAMES",
    "available_mb",
]
