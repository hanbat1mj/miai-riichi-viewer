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
"""Editor stream checks and content ids without inference imports; the requests are ``wire.EditCheck`` and
``wire.EditRequest``."""

from __future__ import annotations

from miai.riichi.modes import bot_for
from miai.riichi.frames import ReviewFrame
from miai.riichi.review_requests import _digest
from miai.server.errors import PlayerError
from miai.riichi.messages import EditReview, MAX_POSITION_EVENTS

EVENTS = {"start_game", "start_kyoku", "tsumo", "dahai", "reach", "reach_accepted", "chi", "pon", "daiminkan", "ankan", "kakan", "kita", "dora"}


def checked_stream(events: object, seat: int) -> list[dict]:
    """One ordered current hand with a timed observation of the viewing seat."""

    if (not isinstance(events, list) or not 3 <= len(events) <= MAX_POSITION_EVENTS
            or not all(isinstance(event, dict) and event.get("type") in EVENTS for event in events)
            or events[0].get("type") != "start_game" or events[1].get("type") != "start_kyoku"):
        raise PlayerError("log_unreadable", "A position is an ordered game opening and current hand.")
    frame = ReviewFrame.read(events, len(events))
    if frame.history != events:
        raise PlayerError("log_unreadable", "A position carries only its current hand.")
    scores = events[1].get("scores")
    hands = events[1].get("tehais")
    fact = events[-1]
    if (not isinstance(scores, list) or len(scores) not in (3, 4) or not 0 <= seat < len(scores)
            or not isinstance(hands, list) or len(hands) != len(scores) or not isinstance(hands[seat], list)
            or len(hands[seat]) != 13 or any(not isinstance(tile, str) for tile in hands[seat])
            or fact.get("tehai_seat") != seat or not isinstance(fact.get("tehai"), list)
            or not 1 <= len(fact["tehai"]) <= 14 or any(not isinstance(tile, str) for tile in fact["tehai"])):
        raise PlayerError("log_unreadable", "The history must contain the seat's deal and current hand observation.")
    if any("completion" in event for event in events):
        # Completing unknown sources is the server's (`prepare`), kept beside the stream it makes; a stream sent in says
        # only what was seen.
        raise PlayerError("log_unreadable", "A position carries no completion of its own.")
    for event in events[2:]:
        if event["type"] in ("tsumo", "dahai", "kakan") and not isinstance(event.get("pai"), str):
            raise PlayerError("log_unreadable", "A draw or play names its tile.")
        if event["type"] == "dahai" and not isinstance(event.get("tsumogiri"), bool):
            raise PlayerError("log_unreadable", "Every discard states whether it was drawn or held.")
        if event["type"] in ("chi", "pon", "daiminkan", "ankan") and (
                not isinstance(event.get("consumed"), list) or any(not isinstance(tile, str) for tile in event["consumed"])):
            raise PlayerError("log_unreadable", "Every call states its consumed tiles.")
    return events


def edit_id(request: EditReview, model: str, *, history_belief: str) -> str:
    """An edited review also carries its source, focus and original table seats."""
    values = None if request.mode == "custom" else bot_for(len(request.events[1]["scores"]), request.mode)
    return _digest({"edit": request.events, "names": request.names, "east": request.east, "seat": request.seat,
                    "mode": request.mode, "values": values, "model": model, "history_belief": history_belief,
                    "edited": request.edited.model_dump(), "miai_seats": request.miai_seats})
