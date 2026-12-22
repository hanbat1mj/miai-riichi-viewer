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
"""Review and simulation compute callbacks for queued work."""

from collections import Counter, deque
import base64
from dataclasses import dataclass, replace
import statistics
import time
from typing import Callable, cast

from riichi_runtime.game.mjai_history import OwnDraws

from miai.riichi.artifact_contract import pool_identity
from miai.riichi.modes import bot_for, catalog_revision
from miai.riichi.prepare_inputs import GENERAL, PrepareInputs, content_id
from miai.riichi.worker.prepared_store import FramesIdentityMismatch, InvalidFrames, PreparedStore
from miai.riichi.worker.import_log import unanswered
from miai.riichi.worker.stage_messages import recorded_game
from miai.riichi.review_requests import (EDITED, IMPORT_SOURCES, PACE_CEILING, PACE_RUNS, REVIEW_SLOW_FACTOR,
                                         SIMULATION_PACE, check_analysis_size, simulation_id)
from miai.riichi.review_store import ReviewStore
from miai.riichi.reviews import Reviewer, SimulationJob, review_payload
from miai.riichi.pool_descriptor import review_paces
from miai.server.broker.jobs import JobTable, Stage
from miai.riichi.messages import REVIEW_QUEUE, SIMULATION_QUEUE, Kind, PreparedRun, SimulationRun
from miai.server.broker.messages import Message
from miai.server.broker.schemas import PROBE
from miai.server.broker.worker import Completed, DurableHandler, Handler, PROBE_HANDLER, StagedHandler, Transfer, body_evidence
from miai.server.errors import PlayerError
from miai.server.faults import Faults
from miai.server.slots import SlotCounters


@dataclass(frozen = True)
class Execution:
    library: object
    reviewer: Reviewer
    simulator: Callable | None


class ReviewHandlers:
    def __init__(self, *, models: dict[str, dict[str, str]], library, forward: Callable, reviewer: Reviewer, simulator: Callable | None, store: ReviewStore,
                 jobs: JobTable, faults: Faults, state: dict, frames: PreparedStore, inputs: PrepareInputs) -> None:
        self.models, self.library, self.model = models, library, pool_identity(models)
        self.reviewer, self.simulator, self.store = reviewer, simulator, store
        self.jobs, self.faults, self.state = jobs, faults, state
        self.forward, self.frames, self.inputs = forward, frames, inputs
        self.identity_rejections = SlotCounters()
        self.paces = deque(review_paces(store.directory), maxlen = PACE_RUNS)
        self.refused: Counter = Counter()
        self.simulation_state: dict = {}
        self.record_state()

    def record_state(self) -> None:
        pace = statistics.median(self.paces)
        self.state.update(model = self.model, pace = pace, pace_above_contract = pace > PACE_CEILING,
                          refused = {}, identity_rejections = self.identity_rejections.snapshot())
        self.simulation_state.update(model = self.model, pace = pace, refused = dict(self.refused))

    def rejected_identity(self) -> None:
        self.identity_rejections.note('identity', at = time.time())
        self.record_state()

    def revision(self, id: str, players: int, mode: str) -> str:
        return catalog_revision(players, mode, self.models)

    def simulation_result(self, message: Message) -> str:
        body = cast(SimulationRun, message.body).simulate
        model = self.revision(body.review, len(body.events[1]["scores"]), body.mode)
        return simulation_id(body.review, body.at, body.deal, body.belief, model)

    def presentation(self, id: str, players: int, bot: str):
        return f"Miai {bot}", self.library.scoring(players, bot)

    def projection_bot(self, id: str, mode: str, players: int) -> str:
        return bot_for(players, mode)

    def evaluate(self, id: str, prepared, *, east: bool):
        return self.forward(prepared)

    def review_result(self, message: Message, input: Message) -> str:
        body = cast(PreparedRun, message.body)
        request = input.body.request
        if (body.seat, body.mode) != (request.seat, request.mode):
            raise InvalidFrames("The prepared analysis differs from the retained request.")
        model = self.revision(message.message_id, len(body.names), body.mode)
        return content_id(input.body, model, history_belief = OwnDraws.name)

    def stored_completion(self, message: Message) -> Completed | None:
        row = self.jobs.get(message.message_id)
        if row is None:
            return None
        if row['result'] is not None:
            result = row['result']
        elif self.store.path(message.message_id).is_file():
            result = message.message_id
        elif row['state'] != 'queued':
            return None
        elif message.kind == Kind.SIMULATION:
            result = self.simulation_result(message)
        elif self.inputs.path(message.message_id).is_file():
            _, input = self.inputs.read(message.message_id)
            result = self.review_result(message, input)
        else:
            return None
        try:
            payload = self.store.stored(result)
        except FileNotFoundError:
            return None
        if payload is None:
            return None
        with self.store.locked():
            if not self.store.path(result).is_file():
                return None
            won = self.store.finish(self.jobs, message.message_id, result, payload,
                finished_at = time.time(), seconds = None, slow = False)
        return Completed(dict(id = message.message_id, status = 'done'), won)

    def cleanup(self, id: str) -> None:
        self.frames.remove(id)
        self.inputs.remove(id)

    def review(self, message: Message, id: str) -> dict | Transfer:
        body = cast(PreparedRun, message.body)
        _, input = self.inputs.read(id)
        result = self.review_result(message, input)
        began = time.monotonic()
        try:
            if body.frames.contract_sha256 != self.frames.digest:
                self.rejected_identity()
                return self.rebuild(message, input.body, failure = False, reason = 'frames_identity')
            reference, prepared = self.frames.read(id, seat = body.seat, bot = self.projection_bot(id, body.mode, len(body.names)))
            if reference != body.frames:
                raise InvalidFrames('The referenced frames differ from the verified artifact.')
        except FramesIdentityMismatch:
            self.rejected_identity()
            return self.rebuild(message, input.body, failure = False, reason = 'frames_identity')
        except InvalidFrames:
            return self.rebuild(message, input.body, failure = True, reason = 'frames_invalid')
        events = list(prepared.events)
        game = recorded_game(body.names, body.east, events)
        estimate = statistics.median(self.paces) * len(events)
        self.jobs.prepared(id, events = len(events), expected_seconds = estimate)
        reviewed = self.evaluate(id, prepared, east = body.east)
        unknown = unanswered(prepared) if body.source in IMPORT_SOURCES else set()
        if unknown:
            # No answer is not a pass. Preserve the options, excluding the move from agreement and loss.
            reviewed = replace(reviewed, decisions = [
                replace(d, played = None, reason = None) if d.at in unknown and d.reason == "missing_information" else d
                for d in reviewed.decisions])
        if any(decision.reason is not None for decision in reviewed.decisions):
            raise ValueError('A prepared review reached the model with an unjudged decision.')
        name, scoring = self.presentation(id, len(game.names), prepared.bot)
        payload = review_payload(game, body.seat, body.mode, reviewed, body.results,
                                 bot_name = name, scoring = scoring, miai_seats = body.miai_seats)
        if body.edited is not None:
            payload['edited'] = body.edited
        seconds = time.monotonic() - began
        won = self.store.publish(self.jobs, id, result, payload, finished_at = time.time(), seconds = seconds,
                                 slow = seconds > REVIEW_SLOW_FACTOR * estimate)
        if won and body.source != EDITED and events:
            self.paces.append(seconds / len(events))
        with self.store.locked():
            self.cleanup(id)
        self.record_state()
        return dict(id = id, status = 'done')

    def rebuild(self, message: Message, body, *, failure: bool, reason: str) -> dict | Transfer:
        id = message.message_id
        with self.store.locked():
            row = self.jobs.get(id)
            if row['state'] != 'queued':
                return dict(id = id, status = row['state'])
            self.frames.discard(id)
            if failure:
                self.jobs.stage_failure(message, Stage(row['queue'], row['kind']))
        return Transfer(Stage(GENERAL, Kind.PREPARE.value, rebuild = True),
            Message(id, message.request_id, time.time(), Kind.PREPARE, body, schemas = self.inputs.schemas), reason)

    def simulate(self, message: Message, id: str) -> dict:
        body = cast(SimulationRun, message.body)
        result = self.simulation_result(message)
        source = body.simulate
        bot = self.projection_bot(source.review, source.mode, len(source.events[1]["scores"]))
        job = SimulationJob(result, bot = bot, client = body.client, **source.model_dump())
        job.started = time.monotonic()
        def prepared_review(game, seat, bot):
            check_analysis_size(len(game.events), multiplier = SIMULATION_PACE)
            self.jobs.prepared(id, events = len(game.events), expected_seconds = job.estimate(statistics.median(self.paces)))
            return self.reviewer(game, seat, bot)
        try:
            payload = job.run(Execution(self.library, prepared_review, self.simulator), record_id = message.request_id)
            seconds = time.monotonic() - job.started
            self.store.publish(self.jobs, id, result, payload, finished_at = time.time(), seconds = seconds,
                               slow = seconds > REVIEW_SLOW_FACTOR * job.estimate(statistics.median(self.paces)))
            return dict(id = id, status = 'done')
        except PlayerError as error:
            self.refused[error.code] += 1
            raise
        finally:
            self.record_state()

    def prepared_handler(self) -> StagedHandler:
        prepare = Stage(GENERAL, Kind.PREPARE.value, rebuild = True)
        return StagedHandler(self.review, self.replay_input, self.store.locked, self.stored_completion, (prepare,), self.cleanup)

    def review_handlers(self) -> dict[str, dict[str, Handler]]:
        simulation = DurableHandler(self.simulate, body_evidence, self.store.locked, self.stored_completion)
        return {
            REVIEW_QUEUE: {PROBE: PROBE_HANDLER, Kind.REVIEW: self.prepared_handler()},
            SIMULATION_QUEUE: {PROBE: PROBE_HANDLER, Kind.SIMULATION: simulation},
        }

    def review_state(self) -> dict[str, dict]:
        return {REVIEW_QUEUE: self.state, SIMULATION_QUEUE: self.simulation_state}

    def edit_handlers(self) -> dict[str, Handler]:
        return {PROBE: PROBE_HANDLER, Kind.EDIT_REVIEW: self.prepared_handler()}

    def replay_input(self, message: Message) -> dict:
        contract = self.frames.identities[len(message.body.names)]
        return dict(pin = contract.pin, encoding = contract.encoding, body = message.body.model_dump(),
                    retained_input_gzip_base64 = base64.b64encode(self.inputs.path(message.message_id).read_bytes()).decode())
