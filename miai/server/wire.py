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
"""What crosses the page boundary in every game: the shared declarations.

Every message a page and a server exchange is declared here or in its game's ``miai/<game>/wire.py`` as a
``TypedDict`` that forbids keys it does not name. The servers validate what they send against these types (FastAPI
for HTTP answers, ``miai.server.room_gateway`` for socket messages) and parse what they receive with them; the contract and
the pages' TypeScript are derived from them (``miai.server.contract``, ``miai.server.contract_ts``). Builders keep
returning plain dicts.

Room messages carry the game's seat and room types.
"""

from __future__ import annotations

from typing import Annotated, Generic, Literal, TypedDict, TypeVar, Union

from pydantic import ConfigDict, Field, with_config

from miai.server.errors import (
    FATAL_SOCKET_ERROR_CODES,
    PLAYER_ERROR_CODES,
    ErrorParams,
    MoveRefusalCode,
    PlayerErrorCode,
    RefusalCode,
)

FORBID = ConfigDict(extra = "forbid")

S = TypeVar("S")
R = TypeVar("R")
V = TypeVar("V")
M = TypeVar("M")
A = TypeVar("A")

# ---- errors --------------------------------------------------------------------


@with_config(FORBID)
class ErrorDetail(TypedDict):
    code: PlayerErrorCode
    # English, for logs and direct API callers; pages show the code in the player's language.
    message: str
    params: ErrorParams


@with_config(FORBID)
class ErrorEnvelope(TypedDict):
    """Every refused page request, on every page server and for every status."""

    detail: ErrorDetail


# ---- socket --------------------------------------------------------------------


@with_config(FORBID)
class Hello(TypedDict):
    type: Literal["hello"]
    player_token: str
    protocol: str


@with_config(FORBID)
class Ping(TypedDict):
    type: Literal["ping"]


@with_config(FORBID)
class Action(TypedDict, Generic[A]):
    """A move, answering the decision the page drew it from: a move to a decision the table has left is refused."""

    type: Literal["action"]
    action: A
    decision_key: str
    submission: str


@with_config(FORBID)
class Pong(TypedDict):
    type: Literal["pong"]


@with_config(FORBID)
class Refusal(TypedDict):
    type: Literal["error"]
    code: RefusalCode
    message: str
    params: ErrorParams


@with_config(FORBID)
class MoveRefusal(TypedDict):
    """A move the table did not take, naming the decision it answered so the page drops exactly that move."""

    type: Literal["error"]
    code: MoveRefusalCode
    message: str
    params: ErrorParams
    decision_key: str
    submission: str


@with_config(FORBID)
class OutdatedRefusal(TypedDict):
    """The page names another contract than the server's, which it names here so the page can wait for its entry."""

    type: Literal["error"]
    code: Literal["page_outdated"]
    message: str
    params: ErrorParams
    protocol: str


SocketRefusal = Annotated[Union[Refusal, MoveRefusal, OutdatedRefusal], Field(discriminator = "code")]


@with_config(FORBID)
class RoomMessage(TypedDict, Generic[S, R]):
    """A room whose game has not started."""

    type: Literal["room"]
    ready: Literal[False]
    your_seat: S
    revision: int
    submission: str
    refusal: MoveRefusal | None
    room: R


@with_config(FORBID)
class StateMessage(TypedDict, Generic[S, R, V, M]):
    type: Literal["state"]
    ready: Literal[True]
    your_seat: S
    revision: int
    submission: str
    refusal: MoveRefusal | None
    room: R
    view: V
    match: M


@with_config(FORBID)
class RoomAnswer(TypedDict, Generic[R]):
    """``GET /api/rooms/{code}``."""

    ready: bool
    room: R


# ---- page problems -------------------------------------------------------------


PageProblemKind = Literal["render", "error", "rejection", "unavailable"]


@with_config(FORBID)
class PageProblem(TypedDict):
    """``POST /api/page-problems``: one problem a page met. ``route`` is the page's route pattern (``/p/:code``),
    never the path it was opened at; ``build`` the page's own build identity; ``component_stack`` React's, for a
    render failure, else empty."""

    kind: PageProblemKind
    route: str
    build: str
    message: str
    stack: str
    component_stack: str


@with_config(FORBID)
class PageProblemAnswer(TypedDict):
    recorded: Literal[True]


# The declarations Viewer shares with @miai/ui.
SHARED_TYPES: dict[str, object] = dict(
    ErrorEnvelope = ErrorEnvelope,
    Hello = Hello,
    Ping = Ping,
    Pong = Pong,
    SocketRefusal = SocketRefusal,
    PageProblem = PageProblem,
    PageProblemAnswer = PageProblemAnswer,
)
SHARED_CONSTANTS: dict[str, tuple[str, ...]] = dict(
    player_error_codes = PLAYER_ERROR_CODES,
    fatal_socket_error_codes = FATAL_SOCKET_ERROR_CODES,
)


__all__ = [
    "Action",
    "ErrorDetail",
    "ErrorEnvelope",
    "FORBID",
    "Hello",
    "MoveRefusal",
    "OutdatedRefusal",
    "PageProblem",
    "PageProblemAnswer",
    "PageProblemKind",
    "Ping",
    "Pong",
    "Refusal",
    "RoomAnswer",
    "RoomMessage",
    "SHARED_CONSTANTS",
    "SHARED_TYPES",
    "SocketRefusal",
    "StateMessage",
]
