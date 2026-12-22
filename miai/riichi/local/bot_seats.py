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
"""Desktop table seats use the ordinary Riichi runtime transaction and a user-selected decision source."""

from __future__ import annotations

from riichi_runtime.seats.service import SeatService
from riichi_runtime.game.mikiri_seat_service import MikiriCodec, MikiriSeatService
from riichi_runtime.game.mjai_tiles import table_reaction
from riichi_runtime.game.seat_common import MahjongAction

from miai.riichi.local.bot_connection import BotError
from miai.riichi.local.bots import BotSession


class BotCodec(MikiriCodec):
    """Riichi runtime owns the snapshot and duplicate receipts. Only projection runs locally."""

    def __init__(self, owner, session: BotSession, projection: str) -> None:
        super().__init__(owner.model, owner.identity)
        self.bot = session
        self.projection = projection

    def accept(self, state, events):
        legal, _ = super().accept(state, events)
        delta = events[1:] if events and events[0]['type'] == 'start_game' else events
        return legal, delta

    def prepare(self, state) -> tuple[list[dict], list[dict] | None]:
        settings = state.settings
        projector = self.model.library.new_projector(players = self.model.players, seat = settings['seat'],
            east_only = settings['east'], bot = self.projection)
        try:
            projector.apply(state.opening)
            start = 0
            legal = []
            for i, event in enumerate(state.events):
                if event['type'] == 'start_kyoku':
                    start = i
                frame = projector.apply(event)
                if frame is not None:
                    legal = [table_reaction(move) for _, move in frame.actions]
            state.events = state.events[start:]
            return legal, None
        finally:
            projector.close()

    def read(self, state, cache, prepared, *, ends_at) -> MahjongAction:
        legal, delta = prepared
        if delta is None:
            # Re-reading a timed-out request. Its previous socket may have consumed the delta.
            self.bot.close(completed = False)
            delta = state.events
        if not legal:
            raise BotError('The seat has no legal action at this step.')
        return self.bot.decide(state.settings, state.events, delta, legal, role = 'play').action()


class BotSeat(MikiriSeatService):
    def __init__(self, owner, session: BotSession, projection: str) -> None:
        self.storage = owner.storage
        self.codec = BotCodec(owner, session, projection)
        self.service = SeatService(self.codec, storage = self.storage)
