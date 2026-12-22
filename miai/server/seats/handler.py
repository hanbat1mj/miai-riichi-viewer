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
"""Shared seat admission and error boundary for tables and API calls."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Generic, Protocol, TypeVar

from miai.server.broker.messages import Message
from miai.server.broker.schemas import PROBE
from miai.server.broker.worker import PROBE_HANDLER
from miai.server.faults import Faults, place_here
from miai.server.seats.admission import CacheEntry, SeatStorageFull
from miai.server.seats.messages import SeatCapacityRefusal, SeatInputRefusal, SeatStaleRefusal, SeatUnknownRefusal
from miai.server.seats.turns import Decisions


@dataclass(frozen = True)
class SeatErrors:
    stale: type[Exception]
    missing: type[Exception]
    invalid: tuple[type[Exception], ...]


Call = TypeVar("Call")


class SeatAccess(Protocol):
    """The seat operations and counts shared by table and Action callers."""

    capacity: int
    external_capacity: int
    caches: int

    def held(self) -> dict[str, int]: ...
    def cached(self) -> dict[str, int]: ...
    def refusal(self, origin: str, seat_id: str) -> SeatCapacityRefusal | None: ...
    def before_call(self, origin: str, seat_id: str) -> CacheEntry | SeatCapacityRefusal: ...
    def after_call(self, origin: str, seat_id: str, entry: CacheEntry) -> None: ...


class CompiledSeatHandler(ABC, Generic[Call]):
    """Seat checks and error handling for local calls and table deliveries."""

    call_type: type[Call]
    kind: str
    fault_code: str

    def __init__(self, seats: dict, *, admission: SeatAccess, errors: SeatErrors,
                 faults: Faults, clock: Callable[[], float]) -> None:
        self.seats, self.clock = seats, clock
        self.admission, self.errors, self.faults = admission, errors, faults

    def handle(self, message: Message, id: str) -> dict:
        call = message.body
        if type(call) is not self.call_type or id != call.request_id:
            raise ValueError("Seat work requires the same body and broker request identity.")
        return self.run(call, enqueued_at = message.enqueued_at, record_id = message.request_id)

    def run(self, call: Call, *, enqueued_at: float, record_id: str) -> dict:
        seats = self.seats[call.origin]
        if call.op == "close":
            seats.close(call.seat_id)
            return dict(ok = True)
        if call.op == "start":
            try:
                refusal = self.admission.refusal(call.origin, call.seat_id)
            except SeatStorageFull as error:
                self.faults.record(self.fault_code, str(error), evidence = call.model_dump(),
                                   request_id = record_id, place = place_here())
                raise
            if refusal is not None:
                return refusal.model_dump()
        entry = self.admission.before_call(call.origin, call.seat_id)
        if isinstance(entry, SeatCapacityRefusal):
            return entry.model_dump()
        timelimit = (
            None
            if call.remaining_ms is None
            else max(0.0, call.remaining_ms / 1000.0 - max(0.0, self.clock() - enqueued_at))
        )
        try:
            return self.decide(seats, call, timelimit)
        except self.errors.stale:
            return SeatStaleRefusal(refusal = "stale").model_dump()
        except self.errors.missing:
            return SeatUnknownRefusal(refusal = "UnknownSeat").model_dump()
        except self.errors.invalid as error:
            return SeatInputRefusal(refusal = "input", reason = str(error)).model_dump()
        finally:
            self.admission.after_call(call.origin, call.seat_id, entry)

    @abstractmethod
    def decide(self, seats: Any, call: Call, timelimit: float | None) -> dict:
        """Apply exactly one game-specific start or delta under the admission bracket."""

    def handlers(self, decisions: Decisions) -> dict:
        return {PROBE: PROBE_HANDLER, self.kind: decisions.handler(self.handle)}
