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
"""Names of the website bots. Engine scoring belongs to the bot."""

from typing import Protocol

from miai.riichi.messages import REVIEW_MODES
from miai.server.errors import PlayerError

BOT_IDS = {"first": "A", "balanced": "B", "avoid_fourth": "C", "avoid_third": "C", "human": "H"}


def bot_for(players: int, mode: str) -> str:
    if mode not in REVIEW_MODES[players]:
        raise PlayerError("review_mode_mismatch", f"Choose a mode for a {players}-player game.")
    return BOT_IDS[mode]


def catalog_revision(players: int, mode: str, models: dict[str, dict[str, str]]) -> str:
    """Admission and execution must identify the same revision for an integrated review."""
    return models[str(players)][bot_for(players, mode)]


class Scoring(Protocol):
    place_points: tuple[float, ...]
    points_per_pt: int

    def pt(self, value: float) -> float: ...


def finish_scoring(scoring: Scoring | None) -> dict:
    """Keep the finish bonuses and their unit together, including for archived games."""
    if scoring is None or not scoring.place_points:
        return dict(place_points = [], points_per_pt = None)
    return dict(place_points = list(scoring.place_points), points_per_pt = scoring.points_per_pt)
