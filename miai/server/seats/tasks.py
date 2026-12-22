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
"""Submit decisions and decode committed seat outcomes."""

from __future__ import annotations

from pydantic import TypeAdapter

from miai.server.broker.messages import Message
from miai.server.broker.schemas import Body
from miai.server.seats.messages import (
    SeatCapacityRefusal, SeatInputRefusal, SeatStaleRefusal, SeatUnknownRefusal,
)
from miai.server.seats.turns import Decisions


class SeatCapacityError(RuntimeError):
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        super().__init__("Every player is taken; retry later.")


class SeatInputError(ValueError):
    pass


class SeatUnknownError(SeatInputError):
    def __init__(self, seat_id: str) -> None:
        self.seat_id = seat_id
        super().__init__("This player has no active game; start a new game with this player.")


class SeatStaleError(SeatInputError):
    def __init__(self) -> None:
        super().__init__("This query was superseded by a newer one.")


REFUSAL = TypeAdapter(SeatCapacityRefusal | SeatInputRefusal | SeatUnknownRefusal | SeatStaleRefusal)


def check_decision(seat_id: str, request_id: str, answer: dict) -> None:
    if "failure" in answer:
        raise RuntimeError(f"Seat worker failed: {answer['failure']}")
    if "refusal" in answer:
        refusal = REFUSAL.validate_python(answer)
        if isinstance(refusal, SeatCapacityRefusal):
            raise SeatCapacityError(refusal.capacity)
        if isinstance(refusal, SeatUnknownRefusal):
            raise SeatUnknownError(seat_id)
        if isinstance(refusal, SeatStaleRefusal):
            raise SeatStaleError()
        raise SeatInputError(refusal.reason)
    if answer["request_id"] != request_id:
        raise ValueError("The seat decision has a different identity.")


async def seat_decision(decisions: Decisions, queue: str, message: Message, *, seat: str, model: type[Body]) -> dict:
    answer = await decisions.step(queue, message, seat = seat)
    check_decision(seat, message.message_id, answer)
    return model.model_validate(answer).model_dump()
