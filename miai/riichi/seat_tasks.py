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
"""One-way tasks for Riichi live seats."""

from __future__ import annotations

import time
from typing import Literal

from miai.riichi.messages import Kind, SeatAnswer, SeatCall, SeatClose, SeatEvents, SeatStart
from miai.server.broker.messages import Message
from miai.server.seats.tasks import seat_decision
from miai.server.seats.turns import Decisions


SEAT_QUEUE = "riichi.seat.v3"
SEAT_POOLS = ("seat",)


class SeatTasks:
    def __init__(self, decisions: Decisions) -> None:
        self.decisions = decisions

    def _message(self, seat_id: str, request_id: str, op: Literal["start", "decide", "close"],
                 args: SeatStart | SeatEvents | SeatClose, record_id: str) -> Message:
        body = SeatCall(seat_id = seat_id, request_id = request_id, op = op, args = args,
                        remaining_ms = None, origin = "internal")
        return Message(request_id, record_id, time.time(), Kind.SEAT, body, schemas = self.decisions.client.schemas)

    async def choose(self, seat_id: str, request_id: str, op: Literal["start", "decide"],
                     args: SeatStart | SeatEvents, record_id: str) -> dict:
        message = self._message(seat_id, request_id, op, args, record_id)
        return await seat_decision(self.decisions, SEAT_QUEUE, message, seat = seat_id, model = SeatAnswer)

    def closing(self, seat_id: str, request_id: str, record_id: str) -> Message:
        return self._message(seat_id, request_id, "close", SeatClose(), record_id)

    async def close_after(self, seat_id: str, request_id: str, record_id: str, *,
                          decision: str, op: Literal["start", "decide"], args: SeatStart | SeatEvents,
                          trace: str) -> None:
        close = self.closing(seat_id, request_id, record_id)
        pending = self._message(seat_id, decision, op, args, trace)
        await self.decisions.close(SEAT_QUEUE, close, pending = pending)

    async def close(self, seat_id: str, request_id: str, record_id: str) -> None:
        await self.decisions.close(SEAT_QUEUE, self.closing(seat_id, request_id, record_id), pending = None)
