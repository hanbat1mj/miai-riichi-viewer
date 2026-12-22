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
"""The Mikiri seat wrapper behind the shared broker worker."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager, ExitStack
from dataclasses import asdict, dataclass
import hashlib
import time

from miai.riichi.action_examples import FIRST_DISCARD, sanma_opening
from miai.riichi.model_packages import warmup_routes
from miai.riichi.messages import TABLE_QUEUE, Kind, SeatCall, TimedSeatCall
from miai.server.seats.identity import seat_request_id
from miai.server.seats.admission import CachePriority, SeatAdmission
from miai.riichi.miai_seats import seat_budget
from miai.server.seats.handler import CompiledSeatHandler, SeatErrors
from miai.server.broker.client import Transport
from miai.server.broker.runtime import Runtime
from miai.server.seats.turns import decision_worker
from miai.server.broker.worker import Worker
from miai.server.faults import Faults
from miai.server.pin import read_pin


class SeatHandler(CompiledSeatHandler[SeatCall | TimedSeatCall]):
    call_type = SeatCall
    kind = Kind.SEAT
    fault_code = 'local_seat_failed'

    @classmethod
    def for_model(cls, model: SeatModel, faults: Faults) -> SeatHandler:
        return cls(model.seats, admission = model.admission, errors = model.errors, faults = faults, clock = time.time)

    def decide(self, seats, call: SeatCall | TimedSeatCall, timelimit: float | None) -> dict:
        if call.op == 'start':
            result = seats.start(call.seat_id, call.request_id, call.args.events, seat = call.args.seat,
                bot = call.args.bot, east = call.args.east,
                timelimit = timelimit)
        else:
            result = seats.decide(call.seat_id, call.request_id, call.args.events, timelimit = timelimit)
        answer = asdict(result)
        if call.origin == 'external':
            # The Action API's answers say what they chose among. It is read from the committed seat after the
            # decision, so a redelivered call returns the stored answer and reads the same options again; a
            # table's or a bot's call never asks and pays nothing. The read uses the seat's cache inside the
            # same before_call/after_call bracket as the decision: a cache it had to make anew is counted there.
            chosen = seats.options(call.seat_id, call.request_id)
            answer.update(
                options = [dict(event = option.event, probability = option.probability) for option in chosen.options],
                riichi_discards = [dict(event = option.event, probability = option.probability)
                                   for option in chosen.riichi_discards])
        return answer


@dataclass(frozen = True)
class SeatModel:
    seats: object
    hashes: dict[str, dict[str, str]]
    resources: ExitStack
    errors: SeatErrors
    admission: SeatAdmission
    warmup_bots: list[tuple[int, str]]

    def warm_up(self, worker_id: str) -> None:
        openings = {3: sanma_opening(), 4: FIRST_DISCARD}
        for players, bot in self.warmup_bots:
            opening = openings[players]
            seat_id = hashlib.sha256(f'warmup:{worker_id}:{players}:{bot}'.encode()).hexdigest()[:32]
            try:
                result = self.seats['internal'].start(seat_id, seat_request_id(seat_id, 1), opening, seat = 0,
                    bot = bot, east = False,
                    timelimit = None)
                if result.timed_out or result.action is None:
                    raise ValueError('The Mikiri seat warm-up did not return an action.')
            finally:
                self.seats['internal'].close(seat_id)

    def close(self) -> None:
        self.resources.close()


class VariantSeats:
    """Every worker can resume a seat from its durable game opening."""

    def __init__(self, seats: dict, storage) -> None:
        self.seats, self.storage = seats, storage

    @classmethod
    def by_origin(cls, models: dict, storage: dict, *, pin: str, seat_type: type) -> dict[str, VariantSeats]:
        return {
            origin: cls({
                route: seat_type(model, storage = owner, identity = model.identity.at_pin(pin))
                for route, model in models.items()
            }, owner) for origin, owner in storage.items()
        }

    def start(self, seat_id, request_id, events, **settings):
        players = events[0]['num_players']
        return self.seats[players, settings["bot"]].start(seat_id, request_id, events, **settings)

    def current(self, seat_id: str):
        from riichi_runtime.game.mikiri_seat_service import MikiriEventSnapshot

        with self.storage.acquire(seat_id) as record:
            state = MikiriEventSnapshot.decode(record.snapshot)
        return self.seats[state.rules.players, state.settings["bot"]]

    def options(self, seat_id: str, request_id: str):
        return self.current(seat_id).options(seat_id, request_id)

    def decide(self, seat_id, request_id, events, *, timelimit):
        began = time.monotonic()
        seat = self.current(seat_id)
        remaining = None if timelimit is None else max(0., timelimit - (time.monotonic() - began))
        return seat.decide(seat_id, request_id, events, timelimit = remaining)

    def close(self, seat_id):
        self.storage.remove(seat_id)


def assemble_seat_model(config: dict, models: dict, storage: dict, stack: ExitStack) -> SeatModel:
    from riichi_runtime.seats.decision import SeatConflict, StaleRequest, UnknownSeat
    from riichi_runtime.rules.errors import MahjongInputError
    from riichi_runtime.game.mikiri_seat_service import MikiriSeats
    from miai.riichi.pool_descriptor import model_hashes
    from miai.server.revision import ROOT

    pin = read_pin(ROOT / 'runtime.lock')
    seats = VariantSeats.by_origin(models, storage, pin = pin, seat_type = MikiriSeats)
    admission = SeatAdmission(storage, **seat_budget(config, models),
                              priority = CachePriority.RESERVED_SHARES, internal_reserve_seats = config['internal_reserve_seats'])
    errors = SeatErrors(StaleRequest, UnknownSeat, (SeatConflict, MahjongInputError))
    return SeatModel(seats, model_hashes(models), stack.pop_all(), errors, admission, warmup_routes(models))


def seat_pool(runtime: Runtime, client: Transport, worker_id: str, *, pool_name: str,
              model: SeatModel) -> AbstractAsyncContextManager[Worker]:
    from miai.riichi.artifact_contract import pool_identity

    handler = SeatHandler.for_model(model, runtime.games["riichi"].faults)
    return decision_worker(runtime, client, worker_id, game = "riichi", pool_name = pool_name,
                           table_queue = TABLE_QUEUE, handlers = handler.handlers,
                           warm_up = lambda: model.warm_up(worker_id), identity = pool_identity(model.hashes),
                           state = dict(models = model.hashes))
