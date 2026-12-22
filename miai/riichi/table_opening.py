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
"""Opening rules shared by table submission and execution."""

from __future__ import annotations

import logging

from miai.riichi.game_book import NAME_LENGTH, ROOM_PLAYERS, available_mb
from miai.riichi.messages import REVIEW_MODES
from miai.server.errors import PlayerError


def check_table_style(players: int, style: str) -> None:
    modes = (*REVIEW_MODES[players], "custom")
    if style not in modes:
        raise ValueError(f"Miai plays {', '.join(modes)}, not {style!r}.")


def checked_open_name(mode: str, length: str, style: str, display_name: str) -> str:
    name = display_name.strip()[:NAME_LENGTH]
    if not name:
        raise ValueError("A player needs a name at the table.")
    if length not in ("single", "east", "south"):
        raise ValueError(f"Unknown game length {length!r}.")
    check_table_style(ROOM_PLAYERS[mode], style)
    return name


class TableCapacity:
    """Each process checks its own free memory and records its own refusals."""

    def __init__(self, min_available_mb: int, log: logging.Logger) -> None:
        if min_available_mb < 0:
            raise ValueError("The memory floor is not negative.")
        self.min_available_mb = min_available_mb
        self.log = log
        self.refused = 0

    def short_of_memory(self) -> bool:
        return bool(self.min_available_mb) and available_mb() < self.min_available_mb

    def check(self) -> None:
        if self.short_of_memory():
            self.refused += 1
            self.log.warning("A table was refused: less than %d MB of memory is available.", self.min_available_mb)
            raise PlayerError("tables_full", "The server is short of memory for another table.")
