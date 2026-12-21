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
"""Refusals a player meets in normal play, with a stable code, and the one error answer of every page server.

The game pages show refusals in the player's language, keyed by ``code`` (declared in ``miai.server.wire``). The
English ``message`` stays for logs and direct API callers. A failure of our own code is a fault: recorded, and
answered with a coded 500.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Literal, get_args

from miai.requests.middleware import facts
from miai.server.faults import Faults, place_of

if TYPE_CHECKING:
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import JSONResponse

    from miai.server.wire import ErrorEnvelope

# ---- the codes: every refusal a player can meet --------------------------------

# A refusal that ends a socket: the room or the seat is gone for good.
GoneCode = Literal["room_not_found", "invalid_token"]
# A move the table did not take. Its refusal names the decision the move answered.
MoveRefusalCode = Literal[
    "move_stale",
    "not_your_turn",
    "move_illegal",
    "hand_over",
    "table_waiting",
    "game_not_started",
    "move_failed",
]
# Every other refusal but the outdated page, which also names the server's contract.
SharedRefusal = Literal[
    GoneCode,
    "invalid_request",
    "service_unavailable",
    "internal_error",
    "not_authorized",
    "room_not_invitable",
    "seat_taken",
    "round_not_finished",
    "hand_not_found",
]
AnalysisRefusal = Literal[
    "link_unrecognized",
    "log_not_found",
    "log_fetch_failed",
    "log_fetch_busy",
    "log_fetch_quota",
    "log_fetch_resting",
    "link_limit",
    "log_unreadable",
    "log_too_long",
    "log_unsupported",
    "review_mode_mismatch",
    "log_no_red_fives",
    "log_negative_scores",
    "log_kuikae",
    "log_outside_our_rules",
    "log_missing_information",
    "log_hand_not_rebuilt",
    "log_ambiguous_record",
    "review_not_found",
    "review_queue_full",
    "review_limit",
    "review_failed",
    "human_check_failed",
    "tables_full",
    "seat_limit",
    "branch_unavailable",
    "game_not_finished",
    "report_limit",
    "dispatch_not_found",
    "evaluation_not_found",
]
RefusalCode = Literal[SharedRefusal, AnalysisRefusal]
PlayerErrorCode = Literal[RefusalCode, MoveRefusalCode, "page_outdated"]
PLAYER_ERROR_CODES: tuple[str, ...] = get_args(PlayerErrorCode)
TABLE_ERROR_CODES: tuple[str, ...] = get_args(Literal[SharedRefusal, MoveRefusalCode, "page_outdated"])
MOVE_REFUSAL_CODES: tuple[str, ...] = get_args(MoveRefusalCode)
# The socket closes after these: a page stops reconnecting (and waits for a matching entry on page_outdated).
FATAL_SOCKET_ERROR_CODES: tuple[str, ...] = (*get_args(GoneCode), "page_outdated")

ErrorParams = dict[str, str | int | float]

# Records a failed request's fault and returns its id. Every page server passes its own to install_error_handlers.
FaultRecorder = Callable[["Request", Exception], str]


class PlayerError(ValueError):
    """A coded refusal raised below the HTTP layer (e.g. claiming a seat)."""

    def __init__(self, code: PlayerErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: PlayerErrorCode = code
        self.message = message
        self.fault: str | None = None


def error_envelope(code: PlayerErrorCode, message: str) -> ErrorEnvelope:
    """The body of every refused page request, for every status; ``params`` is always present."""
    return {"detail": {"code": code, "message": message, "params": {}}}


def player_http_error(status_code: int, code: PlayerErrorCode, message: str, *,
                      headers: dict[str, str] | None = None) -> HTTPException:
    """An HTTPException whose body is the error envelope."""
    # The refusal types also serve configuration tools before HTTP is installed.
    from fastapi import HTTPException
    return HTTPException(status_code = status_code, detail = error_envelope(code, message)["detail"], headers = headers)


def refusal_http_error(exc: ValueError) -> HTTPException:
    """A 400 for a refused request: its own code for a PlayerError, else ``invalid_request``."""
    if isinstance(exc, PlayerError):
        return player_http_error(400, exc.code, exc.message)
    return player_http_error(400, "invalid_request", str(exc))


def service_unavailable_response(message: str) -> JSONResponse:
    """The 503 a page server answers while what it needs is away: the page asks again after a second."""
    from fastapi.responses import JSONResponse
    return JSONResponse(error_envelope("service_unavailable", message), status_code = 503, headers = {"Retry-After": "1"})


def page_fault_recorder(faults: Faults) -> FaultRecorder:
    """Records a failed page request with its method, path and query as evidence."""

    def record(request: Request, error: Exception) -> str:
        return faults.record("page_failed", f"{type(error).__name__}: {error}", request_id = facts(request)["request_id"],
                             evidence = dict(method = request.method, path = request.url.path, query = request.url.query), place = place_of(error))

    return record


def install_error_handlers(app: FastAPI, *, record_fault: FaultRecorder) -> None:
    """Every page server's answer to a failure of its own: the fault is recorded and the request gets a coded 500.

    A page route answers its own malformed requests (``miai.server.protocol.PageRoute``); the Action API,
    ``/internal`` keeps FastAPI's own 422.
    """
    from fastapi.responses import JSONResponse

    @app.exception_handler(Exception)
    async def fault(request: Request, error: Exception) -> JSONResponse:
        facts(request)["fault"] = record_fault(request, error)
        return JSONResponse(error_envelope("internal_error", "The request failed. Try again."), status_code = 500)


__all__ = [
    "ErrorParams",
    "FATAL_SOCKET_ERROR_CODES",
    "FaultRecorder",
    "MOVE_REFUSAL_CODES",
    "MoveRefusalCode",
    "PLAYER_ERROR_CODES",
    "TABLE_ERROR_CODES",
    "PlayerError",
    "PlayerErrorCode",
    "RefusalCode",
    "error_envelope",
    "install_error_handlers",
    "page_fault_recorder",
    "player_http_error",
    "refusal_http_error",
    "service_unavailable_response",
]
