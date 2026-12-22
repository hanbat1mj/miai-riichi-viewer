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
"""Model-free intake, editor completion, refusal and portable-frame preparation."""

from collections import Counter
from dataclasses import replace
import time
from typing import cast

from riichi_runtime.game.prepared_review import PreparedReview
from riichi_runtime.game.recording import UnjudgedSpan
from riichi_runtime.game.review import prepare_review
from riichi_runtime.game.tenhou6 import TenhouGame

from miai.riichi.frames import event_rules
from miai.riichi.modes import bot_for
from miai.riichi.worker.import_log import match_endings, unanswered
from miai.riichi.worker.edits import prepare as prepare_edit
from miai.riichi.prepare_inputs import GENERAL, INTERACTIVE, PrepareInputs
from miai.riichi.worker.prepared_store import FramesIdentityMismatch, InvalidFrames, PreparedStore
from miai.riichi.worker.stage_messages import DESTINATIONS, EDIT, edited_game, input_game, prepared_body
from miai.riichi.review_requests import IMPORT_SOURCES, PASTED, check_analysis_size, review_players
from miai.riichi import reviews
from miai.server.broker.commands import Commands
from miai.server.broker.jobs import Stage
from miai.riichi.messages import CheckedPosition, EditReview, Kind, PrepareCheck, PrepareRun
from miai.server.broker.messages import Message
from miai.server.broker.schemas import PROBE
from miai.server.broker.worker import CommandHandler, Handler, PROBE_HANDLER, StagedHandler, StoredTransfer, Transfer, body_evidence
from miai.server.errors import PlayerError
from miai.server.faults import place_of


def refusal(prepared: PreparedReview, *, imported: bool) -> UnjudgedSpan | None:
    # Preserve the old reviewed_refusal priority without another tracker pass.
    for issue in prepared.issues:
        if issue.reason in ('hand_not_rebuilt', 'ambiguous_record'):
            return issue
    unknown = unanswered(prepared) if imported else set()
    for issue in prepared.refusals:
        if issue.reason != "missing_information" or issue.start not in unknown:
            return issue
    return None


class EditRefusal(PlayerError):
    def __init__(self, error: PlayerError, conflict: dict) -> None:
        super().__init__(error.code, error.message)
        self.conflict = conflict


class PrepareHandlers:
    def __init__(self, *, frames: PreparedStore, inputs: PrepareInputs,
                 faults, library, prepare = prepare_review, check = prepare_edit, clock = time.time) -> None:
        self.library, self.frames, self.inputs, self.faults = library, frames, inputs, faults
        self.prepare, self.check, self.clock = prepare, check, clock
        self.commands = Commands(inputs.jobs.database)
        self.refused = Counter()
        self.state = dict(refused = {}, pasted_unreadable = 0)

    def projection_bot(self, id: str, mode: str, players: int) -> str:
        return bot_for(players, mode)

    def cleanup(self, id: str) -> None:
        self.frames.remove(id)
        self.inputs.remove(id)

    def stored_transfer(self, message: Message) -> StoredTransfer | None:
        body = cast(PrepareRun, message.body)
        row = self.inputs.jobs.get(message.message_id)
        if row['final_destination'] != body.target:
            raise ValueError('Preparation input must retain its admitted destination class.')
        if row['state'] != 'queued':
            return None
        request = body.request
        players = review_players(request)
        if players is None:
            return None
        try:
            reference, _ = self.frames.read(message.message_id, seat = request.seat,
                bot = self.projection_bot(message.message_id, request.mode, players))
        except (InvalidFrames, FramesIdentityMismatch):
            return None

        def restore() -> Transfer:
            return self.forward(message, body, self.read(body), reference, self.completion(body))

        return StoredTransfer(restore)

    def read(self, body: PrepareRun) -> TenhouGame:
        game = input_game(body)
        check_analysis_size(len(game.events))
        if not isinstance(body.request, EditReview) and body.request.source in IMPORT_SOURCES:
            matched = match_endings(game, self.library)
            if matched is not game:
                check_analysis_size(len(matched.events))
            return matched
        return game

    def completion(self, body: PrepareRun) -> dict | None:
        """An edited stream's completion, from the same deterministic model-free check that admitted it."""

        request = body.request
        if not isinstance(request, EditReview):
            return None
        return self.check(input_game(body).events, request.seat, east = request.east, library = self.library).completion

    def forward(self, message: Message, body: PrepareRun, game, reference, completion: dict | None) -> Transfer:
        output = prepared_body(body, game, reference, completion)
        kind = Kind.EDIT_REVIEW if body.target == EDIT else Kind.REVIEW
        return Transfer(Stage(body.target, kind.value),
            Message(message.message_id, message.request_id, self.clock(), kind, output, schemas = self.inputs.schemas), 'prepared')

    def admit_edit(self, game: TenhouGame, seat: int, bot: str | None) -> tuple[TenhouGame, dict | None, PreparedReview]:
        # Checks have no mode. Use the table default to shape their frames and apply the job's refusal policy.
        completed = self.check(game.events, seat, east = game.east, library = self.library)
        if completed.conflict is not None:
            raise EditRefusal(PlayerError('log_unreadable', f'The edited stream does not follow at {completed.conflict}.'),
                              completed.conflict)
        game = replace(game, events = completed.events)
        if bot is None:
            bot = self.library.bots(event_rules(game.events).players)[0]
        prepared = self.prepare(game, seat, library = self.library, bot = bot)
        issue = refusal(prepared, imported = False)
        if issue is not None:
            raise EditRefusal(reviews.viewer_refusal(issue.reason, issue.detail),
                              dict(at = issue.start, reason = issue.detail or issue.reason))
        return game, completed.completion, prepared

    def run(self, message: Message, id: str) -> dict | Transfer:
        body = cast(PrepareRun, message.body)
        request = body.request
        try:
            try:
                game = self.read(body)
            except PlayerError as error:
                if not isinstance(request, EditReview) and error.code == 'log_unreadable':
                    if request.source == PASTED:
                        self.state['pasted_unreadable'] += 1
                    else:
                        error.fault = self.faults.record(f'{request.source}_log_refused', str(error), job_id = id,
                                                        evidence = dict(source = request.source, log = request.log), place = place_of(error))
                raise
            completion = None
            if isinstance(request, EditReview):
                if not 0 <= request.edited.focus < len(request.events) or request.results:
                    raise PlayerError('log_unreadable', 'An edited position has a focus inside its stream and no settled results.')
                try:
                    game, completion, prepared = self.admit_edit(game, request.seat, self.projection_bot(id, request.mode, len(game.names)))
                except EditRefusal as error:
                    with self.frames.archive.locked():
                        self.inputs.jobs.failed(id, now = self.clock(), error = error.code, conflict = error.conflict)
                    raise
            else:
                prepared = self.prepare(game, request.seat, library = self.library, bot = self.projection_bot(id, request.mode, len(game.names)))
                issue = refusal(prepared, imported = request.source in IMPORT_SOURCES)
                if issue is not None:
                    raise reviews.viewer_refusal(issue.reason, issue.detail)
            reference = self.frames.write(id, prepared)
            if reference is None:
                return dict(id = id, status = self.inputs.jobs.get(id)['state'])
            return self.forward(message, body, game, reference, completion)
        except PlayerError as error:
            self.refused[error.code] += 1
            self.state['refused'] = dict(self.refused)
            raise

    def check_stream(self, message: Message, id: str) -> dict:
        request = cast(PrepareCheck, message.body)
        # A check publishes no review metadata. Player names do not enter admission.
        game = edited_game([], request.east, request.events)
        try:
            self.admit_edit(game, request.seat, None)
        except EditRefusal as error:
            return CheckedPosition(conflict = error.conflict).model_dump()
        return CheckedPosition(conflict = None).model_dump()

    def handlers(self) -> dict[str, dict[Kind, Handler]]:
        durable = StagedHandler(self.run, body_evidence, self.frames.archive.locked, self.stored_transfer,
                               DESTINATIONS, self.cleanup)
        return {GENERAL: {PROBE: PROBE_HANDLER, Kind.PREPARE: durable},
                INTERACTIVE: {PROBE: PROBE_HANDLER, Kind.PREPARE: durable,
                              Kind.EDIT_CHECK: CommandHandler(self.check_stream, self.commands)}}
