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
"""Riichi work kinds and strict bodies; wire values are shared by every Riichi process."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, get_args

from pydantic import Field, model_validator

from miai.server.seats.messages import Resume
from miai.server.broker.schemas import Body, KindSchema, NO_SOURCE, Schemas


type ThreePlayerMode = Literal["first", "balanced", "avoid_third"]
type FourPlayerMode = Literal["first", "balanced", "avoid_fourth", "human"]
type ReviewMode = ThreePlayerMode | FourPlayerMode
type BotMode = ReviewMode | Literal["custom"]
REVIEW_MODES = {3: get_args(ThreePlayerMode.__value__), 4: get_args(FourPlayerMode.__value__)}
type RoomMode = Literal["1h-2b", "1h-3b"]

TABLE_QUEUE = "riichi.table.cmd.v4"
REVIEW_QUEUE = "riichi.prepared.v4"
SIMULATION_QUEUE = "riichi.prepared.simulation.v3"
REVIEW_QUEUES = (REVIEW_QUEUE, SIMULATION_QUEUE)


class Kind(StrEnum):
    SEAT = "seat.call"
    TABLE = "table.cmd"
    PREPARE = "analysis.prepare"
    EDIT_CHECK = "edit.check"
    REVIEW = "review.run"
    SIMULATION = "simulation.run"
    FETCH = "logs.fetch"
    EDIT_REVIEW = "edit.review"


class SeatStart(Body):
    events: list[dict]
    seat: int = Field(ge = 0, le = 3)
    bot: str
    east: bool


class SeatEvents(Body):
    events: list[dict]


class SeatClose(Body):
    pass


_SEAT_OPERATION_ARGS = {
    'start': SeatStart,
    'decide': SeatEvents,
    'close': SeatClose,
}


class SeatOperation(Body):
    op: Literal['start', 'decide', 'close']
    args: SeatStart | SeatEvents | SeatClose
    remaining_ms: int | None

    @model_validator(mode = 'before')
    @classmethod
    def parse_args_for_operation(cls, data):
        if isinstance(data, dict):
            expected = _SEAT_OPERATION_ARGS.get(data.get('op'))
            raw_args = data.get('args')
            if expected is not None and isinstance(raw_args, dict):
                if expected is SeatClose and raw_args:
                    raise ValueError('The seat close operation takes no arguments.')
                return {**data, 'args': expected.model_validate(raw_args)}
        return data

    @model_validator(mode = 'after')
    def operation_matches_arguments(self):
        expected = _SEAT_OPERATION_ARGS[self.op]
        if type(self.args) is not expected:
            raise ValueError('The seat operation must match its strict argument schema.')
        return self


class AddressedSeatOperation(SeatOperation):
    seat_id: str = Field(pattern = '^[0-9a-f]{32}$')
    request_id: str = Field(pattern = '^[0-9a-f]{32}$')


class SeatCall(AddressedSeatOperation):
    origin: Literal['external', 'internal']


class TimedSeatCall(AddressedSeatOperation):
    """In-process deadline games only. The MQ schema remains SeatCall."""

    origin: Literal['timed']


class SeatAction(Body):
    event: dict
    native_action: int | None
    riichi_discard: int | None


class SeatAnswer(Body):
    request_id: str = Field(pattern = '^[0-9a-f]{32}$')
    action: SeatAction | None
    timed_out: bool


class SeatOption(Body):
    event: dict
    probability: float = Field(ge = 0, le = 1)


class SeatChoice(SeatAnswer):
    """An Action API answer: what its decision chose among and, where it is a riichi, what its declared tile was chosen
    among; each likeliest first, the second empty unless the answer is a riichi."""

    options: list[SeatOption]
    riichi_discards: list[SeatOption]


class SeatRestart(Body):
    seat: int = Field(ge = 0, le = 3)
    game: int = Field(ge = 0)
    reason: Literal['UnknownSeat']


class FramesReference(Body):
    contract_sha256: str = Field(pattern = '^[0-9a-f]{64}$')
    id: str = Field(pattern = '^[0-9a-f]{20}$')
    sha256: str = Field(pattern = '^[0-9a-f]{64}$')
    bytes: int = Field(gt = 0)


class ReviewRun(Body):
    log: dict
    seat: int = Field(ge = 0)
    mode: str
    client: str | None
    source: str
    miai_seats: list[int]


type BranchBelief = Literal["recorded-draws", "recorded-wall"]


class SimulationParameters(Body):
    review: str
    events: list[dict]
    east: bool
    seat: int = Field(ge = 0)
    mode: str
    at: int = Field(ge = 0)
    deal: dict[str, list[int]]
    belief: BranchBelief


class SimulationRun(Body):
    simulate: SimulationParameters
    client: str | None


class LogsFetch(Body):
    source: str
    link: dict


class EditOrigin(Body):
    review: str | None = Field(pattern = "^[0-9a-f]{20}$")
    focus: int = Field(ge = 0)
    edited: list


# One unfinished four-player hand: two openings, 70 draws, 70+16
# discards, 16 chi/pon, four kans, four extra dora, eight riichi events.
MAX_POSITION_EVENTS = 2 + 70 + (70 + 16) + 16 + 4 + 4 + 8


class EditReview(Body):
    events: list[dict] = Field(min_length = 3, max_length = MAX_POSITION_EVENTS)
    seat: int = Field(ge = 0, le = 3)
    east: bool
    names: list[str] = Field(min_length = 3, max_length = 4)
    mode: BotMode
    results: list
    edited: EditOrigin
    client: str | None
    miai_seats: list[int]


_PREPARE_RUN_REQUEST = {
    'riichi.prepared.v4': ReviewRun,
    'riichi.prepared.edit.v4': EditReview,
}


class PrepareRun(Body):
    target: Literal['riichi.prepared.v4', 'riichi.prepared.edit.v4']
    request: ReviewRun | EditReview

    @model_validator(mode = 'before')
    @classmethod
    def parse_request_for_target(cls, data):
        if isinstance(data, dict):
            expected = _PREPARE_RUN_REQUEST.get(data.get('target'))
            raw_request = data.get('request')
            if expected is not None and isinstance(raw_request, dict):
                return {**data, 'request': expected.model_validate(raw_request)}
        return data

    @model_validator(mode = 'after')
    def target_matches_input(self):
        expected = _PREPARE_RUN_REQUEST[self.target]
        if type(self.request) is not expected:
            raise ValueError('The preparation target must match its strict input class.')
        return self


class PrepareCheck(Body):
    events: list[dict]
    seat: int = Field(ge = 0, le = 3)
    east: bool


class EditConflict(Body):
    at: int = Field(ge = 0)
    reason: str


class CheckedPosition(Body):
    conflict: EditConflict | None


class PreparedRun(Body):
    frames: FramesReference
    names: list[str] = Field(min_length = 3, max_length = 4)
    east: bool
    seat: int = Field(ge = 0, le = 3)
    mode: BotMode
    source: str
    client: str | None
    miai_seats: list[int]
    results: list
    edited: dict | None
    # Always None: nothing sets or reads it. Removing a required field from this contract, which old and new workers
    # share while they switch, takes a rollout of its own.
    events: list[dict] | None


class TableOpen(Body):
    mode: RoomMode
    length: Literal['single', 'east', 'south']
    style: BotMode
    display_name: str
    client: str


class TableFromReview(Body):
    events: list[dict]
    belief: BranchBelief
    at: int = Field(ge = 0)
    seat: int = Field(ge = 0, le = 3)
    style: BotMode
    names: list[str] = Field(min_length = 3, max_length = 4)
    source_length: Literal['east', 'south']
    review: str
    client: str


class TableAction(Body):
    """The message ID names the authenticated input stored by Edge."""

    code: str


class TableLeave(Body):
    code: str
    created_at: float


_TABLE_COMMAND_ARGS = {
    'open': TableOpen,
    'from_review': TableFromReview,
    'action': TableAction,
    'leave': TableLeave,
}


class TableCommand(Body):
    """One command to the Riichi live-table worker (``riichi.table.cmd.v4``)."""

    op: Literal['open', 'from_review', 'action', 'leave']
    args: TableOpen | TableFromReview | TableAction | TableLeave

    @model_validator(mode = 'before')
    @classmethod
    def parse_args_for_operation(cls, data):
        if isinstance(data, dict):
            expected = _TABLE_COMMAND_ARGS.get(data.get('op'))
            raw_args = data.get('args')
            if expected is not None and isinstance(raw_args, dict):
                return {**data, 'args': expected.model_validate(raw_args)}
        return data

    @model_validator(mode = 'after')
    def operation_matches_arguments(self):
        expected = _TABLE_COMMAND_ARGS[self.op]
        if type(self.args) is not expected:
            raise ValueError('The table command must match its strict argument schema.')
        return self


def preparation_source(body: PrepareRun) -> str:
    return 'edited' if isinstance(body.request, EditReview) else body.request.source


def recorded_source(body) -> str:
    return body.source


SCHEMAS = Schemas({
    Kind.SEAT.value: KindSchema(SeatCall, 'seat', NO_SOURCE),
    "riichi.table.resume": KindSchema(Resume, "table", NO_SOURCE),
    Kind.TABLE.value: KindSchema(TableCommand, 'table', NO_SOURCE),
    Kind.PREPARE.value: KindSchema(PrepareRun, 'prepare', preparation_source),
    Kind.EDIT_CHECK.value: KindSchema(PrepareCheck, 'prepare', NO_SOURCE),
    Kind.REVIEW.value: KindSchema(PreparedRun, 'review', recorded_source),
    Kind.SIMULATION.value: KindSchema(SimulationRun, 'review', NO_SOURCE),
    Kind.FETCH.value: KindSchema(LogsFetch, 'fetch', recorded_source),
    Kind.EDIT_REVIEW.value: KindSchema(PreparedRun, 'review', recorded_source),
})
