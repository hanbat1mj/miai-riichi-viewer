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
"""What crosses the page boundary in Riichi: its declarations over the shared ones of ``miai.server.wire``.

Each host derives its contract from the routes it mounts and the shared table socket.

A review is served as ``review_store.shown`` makes it from the stored FORMAT 4 payload: the store's fields as kept, its
chances and classes at the precision the page draws them, its agreement and its mode's place points.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, NotRequired, Optional, Required, TypedDict, Union

from pydantic import BaseModel, Field, StrictInt, TypeAdapter, with_config

from miai.riichi.messages import MAX_POSITION_EVENTS, REVIEW_MODES, BotMode, BranchBelief, ReviewMode, RoomMode
from miai.server.wire import (
    FORBID,
    Action,
    Hello,
    Ping,
    Pong,
    RoomAnswer,
    RoomMessage,
    SocketRefusal,
    StateMessage,
)

REVIEW_ID_PATTERN = r"^[0-9a-f]{20}$"


# ---- events -------------------------------------------------------------------

# A tenhou.net/6 log as its site or this server writes it: kept whole, every key as it came.
type TenhouLog = dict[str, Any]
# A hand's result entry as a tenhou.net/6 log states it: its head (a win's or a draw's name), then its figures.
type ResultEntry = list[Any]


@with_config(FORBID)
class CompletedField(TypedDict):
    """A field of an event the server completed by a named belief, not by the record."""

    at: int
    field: str
    slot: NotRequired[int]


@with_config(FORBID)
class Completion(TypedDict):
    belief: str
    fields: list[CompletedField]


@with_config(FORBID)
class MjaiEvent(TypedDict, total = False):
    """One MJAI event as the Riichi runtime writes it, a kind naming the fields it has: every hand face up in a review, other
    seats' tiles ``?`` at a live table. Tile names: 1m..9m, 1p.., 1s.., E S W N P F C, 5mr 5pr 5sr."""

    # start_game, start_kyoku, tsumo, dahai, reach, reach_accepted, chi, pon, daiminkan, ankan, kakan, kita, dora, hora,
    # ryukyoku, end_kyoku, end_game; an option that passes a claim is `none`.
    # A North extraction, both as an option and when played, has type "kita", actor and pai "N".
    type: Required[str]
    # A live table's start_game: the seat it is sent to.
    id: int
    actor: int
    target: int
    pai: str
    tsumogiri: bool
    consumed: list[str]
    names: list[str]
    num_players: int
    aka_flag: bool
    # A recorded game's rule, as its log states it.
    rule: dict[str, Any]
    bakaze: str
    kyoku: int
    honba: int
    kyotaku: int
    oya: int
    dora_marker: str
    scores: list[int]
    deltas: list[int]
    tehais: list[list[str] | None]
    # A win's: the winner's concealed tiles, without the winning tile.
    tehai: list[str]
    # The observer of a timed private hand fact, whatever the event's actor.
    tehai_seat: int
    tehai_drawn: str | None
    completion: Completion
    ura_markers: list[str]
    reason: str
    # A win's details as its record states them: each yaku with its han (none for a yakuman), the point line, the
    # liable seat; a live table's own win also states its fu and han.
    yaku: list[tuple[str, int | None]]
    points: str
    pao: int | None
    fu: int | None
    han: int | None


# ---- reviews ----------------------------------------------------------------------


@with_config(FORBID)
class ReviewOption(TypedDict):
    # The move: `none` passes a claim.
    event: MjaiEvent
    p: float
    # The first outcome classes in units of 1/10000, in the server's order, at the step a bar can show.
    classes: list[int]
    # Expected final worth in hundredths of 10,000 points. Policy-only rows have empty classes and null worth.
    reward: int | None


@with_config(FORBID)
class ReviewDecision(TypedDict):
    # Index of the event the decision follows.
    at: int
    # The played option's index; none where the log cannot tell.
    played: int | None
    # The played move is Miai's likeliest; none for a decision not judged.
    matched: bool | None
    bad: bool | None
    # Likeliest first.
    options: list[ReviewOption]
    # Where Miai's likeliest option is a riichi, a chi or a pon: the discards it leads to; empty everywhere else.
    speculative_discards: list[ReviewOption]


@with_config(FORBID)
class HeldTile(TypedDict):
    """A held tile's deal-in chances against each opponent (next, opposite, previous), six point tiers each."""

    pai: str
    seats: list[list[int]]


@with_config(FORBID)
class ReviewTiles(TypedDict):
    """A held-tile table after event ``at``."""

    at: int
    tiles: list[HeldTile]


@with_config(FORBID)
class ReviewSummary(TypedDict):
    decisions: int
    matched: int
    bad: int
    # The sum of each judged decision's closeness to Miai's move (``review_store.agreement``).
    agreement: float


@with_config(FORBID)
class ReviewBranch(TypedDict):
    """A simulation's: the review whose hand Miai played on, from the point where ``at`` of its events had happened, and
    where each draw and indicator after it came from, in event order."""

    review: str
    at: int
    belief: str
    sources: list[Literal["recorded", "sampled", "borrowed"]]


@with_config(FORBID)
class EditedFrom(TypedDict):
    """An edited game's: the review it was edited from, the event its frame showed, the events edited, and what the
    server completed of the stream by a named belief (``belief``, none where it completed nothing)."""

    review: str | None
    focus: int
    edited: list[int]
    completion: Completion
    belief: str | None


@with_config(FORBID)
class Review(TypedDict):
    """A finished review, FORMAT 4."""

    format: Literal[4]
    names: list[str]
    # The seats Miai played, in log order.
    miai_seats: list[int]
    seat: int
    mode: BotMode
    bot_name: str
    east: bool
    events: list[MjaiEvent]
    # Each hand's result entry as its tenhou.net/6 log states it.
    results: list[ResultEntry]
    decisions: list[ReviewDecision]
    # Tables after each event that gives the reviewed seat a new observation, in event order.
    tiles: list[ReviewTiles]
    summary: ReviewSummary
    # Each place's points under the mode, in finishing order.
    place_points: list[float]
    points_per_pt: int | None
    # Only a simulation's and only an edited game's.
    branch: NotRequired[ReviewBranch]
    edited: NotRequired[EditedFrom]


@with_config(FORBID)
class EditConflict(TypedDict):
    """Where the tracker could not follow an edited stream: the frame and why."""

    at: int
    reason: str


@with_config(FORBID)
class Queued(TypedDict):
    id: str
    status: Literal["queued"]
    # Reviews ahead of it.
    ahead: int
    # Seconds already spent waiting and estimated total wait until the review starts.
    elapsed: float
    estimate: float


@with_config(FORBID)
class Running(TypedDict):
    id: str
    status: Literal["running"]
    ahead: int
    # Seconds so far of the `estimate` the server expects the review to take.
    elapsed: float
    estimate: float


@with_config(FORBID)
class Failed(TypedDict):
    id: str
    status: Literal["failed"]
    error: str
    # Where the tracker could not follow an edited stream; absent for any other failure.
    conflict: NotRequired[EditConflict]


@with_config(FORBID)
class Finished(TypedDict):
    id: str
    status: Literal["done"]


@with_config(FORBID)
class FinishedReview(TypedDict):
    id: str
    reviewer: Literal["miai", "external"]
    status: Literal["done"]
    review: Review


# What asking for a review answers: where it stands.
type ReviewProgress = Annotated[Union[Queued, Running, Failed, Finished], Field(discriminator = "status")]
# What a review's page reads: where it stands, the review itself once it is done.
type ReviewStatus = Annotated[Union[Queued, Running, Failed, FinishedReview], Field(discriminator = "status")]


# ---- requests -------------------------------------------------------------------


class TableRequest(BaseModel):
    mode: RoomMode
    east: bool
    # A single hand: East 1 of a hanchan, the game over at its end (with ``east`` false).
    single: bool = False
    style: ReviewMode
    display_name: str


class SeatRequest(BaseModel):
    player_token: str


class BranchRequest(BaseModel):
    """The number of events shown at a review frame and how to draw from the wall after it."""

    at: int
    belief: BranchBelief


class LinkRequest(BaseModel):
    link: str


class ReviewRecord(BaseModel):
    log: dict
    seat: int
    mode: BotMode


class ReviewRequest(BaseModel):
    log: dict
    seat: int = Field(ge = 0, le = 3)
    mode: ReviewMode


class EditCheck(BaseModel):
    """A seat's own stream, edited on the page, to be checked before it is asked for."""

    seat: int = Field(ge = 0, le = 3)
    east: bool
    events: list[dict] = Field(min_length = 3, max_length = MAX_POSITION_EVENTS)


class EditRequest(BaseModel):
    """A seat's own stream, edited on the page, and what its review keeps of where it came from."""

    names: list[str] = Field(min_length = 3, max_length = 4)
    seat: int = Field(ge = 0, le = 3)
    east: bool
    mode: ReviewMode
    events: list[dict] = Field(min_length = 3, max_length = MAX_POSITION_EVENTS)
    # The review it was opened from, if any, and the event its frame shows.
    source: Optional[str] = Field(default = None, pattern = REVIEW_ID_PATTERN)
    # Each finished hand's result entry, as the log or the review it came from states it: the page shows them.
    results: list = Field(default_factory = list, max_length = 64)
    focus: int = Field(ge = 0)


# ---- answers ----------------------------------------------------------------------


@with_config(FORBID)
class HumanCheck(TypedDict):
    """The key of the host's request check, when it has one, and the services available to the page."""

    site_key: str | None
    majsoul_links: bool
    tenhou_dispatch: bool
    health: bool


@with_config(FORBID)
class OpenedTable(TypedDict):
    """A new table against three Miai seats: the player's seat and the token that holds it."""

    room_id: str
    your_seat: int
    your_token: str


@with_config(FORBID)
class LeftTable(TypedDict):
    state: Literal["closed", "over"]


@with_config(FORBID)
class KeptLog(TypedDict):
    """Where a finished table's game is kept for good: its id, its tenhou.net/6 log served at ``/log/<id>``."""

    id: str


@with_config(FORBID)
class ReadLink(TypedDict):
    """A game read from a link, and the seat the link names, if it names one."""

    log: TenhouLog
    seat: int | None


@with_config(FORBID)
class CheckedEdit(TypedDict):
    """An edited stream the tracker can follow (no conflict), or where it cannot."""

    conflict: EditConflict | None


# ---- the live table's socket ------------------------------------------------------


@with_config(FORBID)
class SeatMeta(TypedDict):
    kind: Literal["human", "bot"]
    display_name: str


@with_config(FORBID)
class RoomMeta(TypedDict):
    code: str
    mode: RoomMode
    east: bool
    single: bool
    seats: dict[str, SeatMeta]


@with_config(FORBID)
class NoMatch(TypedDict):
    """A live table plays one game: its socket's match says nothing."""


@with_config(FORBID)
class LiveView(TypedDict):
    """The player's view of a live table: the game so far as the player's seat sees it, and the decision under way."""

    seat: int
    names: list[str]
    miai_seats: list[int]
    east: bool
    single: bool
    # Every event so far as the player's seat receives it: its own deal and draws, other seats' tiles ``?``.
    events: list[MjaiEvent]
    # Each finished hand's result entry, as its tenhou.net/6 log states it.
    results: list[ResultEntry]
    options: list[MjaiEvent]
    riichi_discards: list[MjaiEvent]
    # The decision the options answer: an action names it as its decision key.
    turn: int
    # A hand has ended and the table waits for the player to go on to the next.
    waiting: bool
    over: bool
    # A win is being announced: the page shows its declaration until the server lets its settlement show.
    announcing: bool
    # Each place's points under the style the Miai seats play, first to fourth.
    place_points: list[float]
    points_per_pt: int | None


@with_config(FORBID)
class Pick(TypedDict):
    """One of the table's options, by its place among them."""

    pick: StrictInt


@with_config(FORBID)
class Riichi(TypedDict):
    """A riichi, by its option's place, with its declaration discard, by its place among the riichi's discards."""

    riichi: StrictInt
    discard: StrictInt


@with_config(FORBID)
class NextHand(TypedDict):
    """On to the next hand, from a hand's end."""

    next: Literal[True]


# A move for the decision the action's ``decision_key`` names: the table's turn.
type LiveMove = Union[Pick, Riichi, NextHand]

PageMessage = Annotated[Union[Hello, Ping, Action[LiveMove]], Field(discriminator = "type")]
ServerMessage = Annotated[
    Union[Pong, SocketRefusal, RoomMessage[str, RoomMeta], StateMessage[str, RoomMeta, LiveView, NoMatch]],
    Field(discriminator = "type"),
]
RoomInfo = RoomAnswer[RoomMeta]
PAGE_MESSAGES: TypeAdapter[Any] = TypeAdapter(PageMessage)


# The values the page shares with the server: written to the contract's constants.
CONSTANTS: dict[str, Any] = dict(review_modes = REVIEW_MODES)


__all__ = [
    "CONSTANTS", "BranchRequest", "CheckedEdit", "EditCheck", "EditConflict", "EditRequest",
    "HumanCheck", "KeptLog", "LeftTable", "LinkRequest", "LiveMove", "LiveView", "NextHand", "OpenedTable", "PAGE_MESSAGES",
    "PageMessage", "Pick", "REVIEW_MODES", "ReadLink",
    "Review", "ReviewMode", "ReviewProgress", "ReviewRequest", "ReviewStatus", "Riichi",
    "RoomInfo", "RoomMeta", "SeatRequest", "ServerMessage", "TableRequest", "TenhouLog",
]
