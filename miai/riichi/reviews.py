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
"""Review/simulation computation and ids; delivery and storage live in shared modules."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from riichi_runtime.game.review import Option, ReviewedGame, check_review, summarize
from riichi_runtime.game.tenhou6 import TenhouGame, TenhouLogError, UnsupportedTenhouLog, read_tenhou6

from miai.riichi.modes import Scoring, finish_scoring
from miai.riichi.review_requests import SIMULATION, SIMULATION_PACE, _digest, recorded_result
from miai.riichi.review_store import FORMAT, checked_miai_seats, quantized, quantized_seats
from miai.server.errors import PlayerError

log = logging.getLogger("miai.riichi.server")

# A review that takes longer than this many times what the desk's pace expected of it is slow: the health page's analysis
# turns degraded for its slot.

Reviewer = Callable[[TenhouGame, int, str], ReviewedGame]  # game, seat, bot ID


class ReviewContext(Protocol):
    library: object
    reviewer: Reviewer
    simulator: Callable | None


def read_game(log_json: dict) -> TenhouGame:
    """The game a tenhou.net/6 log records, refused as a player-facing error when it cannot be reviewed."""

    rule = log_json.get("rule")
    if isinstance(rule, dict):
        disp = rule.get("disp")
        red_fields = ("aka", "aka51", "aka52", "aka53")
        if ((any(key in rule for key in red_fields) and not any(rule.get(key) for key in red_fields))
                or (not any(key in rule for key in red_fields) and isinstance(disp, str) and disp and "赤" not in disp)):
            raise PlayerError("log_no_red_fives", "Only games with red fives can be reviewed.")
    hands = log_json.get("log")
    if isinstance(hands, list) and any(isinstance(hand, list) and len(hand) > 1 and isinstance(hand[1], list)
            and any(type(score) is int and score < 0 for score in hand[1]) for hand in hands):
        raise PlayerError("log_negative_scores", "Games continuing below zero points cannot be reviewed.")
    try:
        game = read_tenhou6(log_json)
    except UnsupportedTenhouLog as error:
        raise PlayerError("log_unsupported", str(error)) from None
    except TenhouLogError as error:
        raise PlayerError("log_unreadable", str(error)) from None
    if not game.red:
        raise PlayerError("log_no_red_fives", "Only games with red fives can be reviewed.")
    return game


def recorded_results(log_json: dict) -> list:
    """Each hand ends with its result after three or four sets of seat fields.

    A hand missing its result still occupies its position in the review.
    """
    return [recorded_result(entry) for entry in log_json["log"]]


def viewer_refusal(reason: str, detail: str | None = None) -> PlayerError:
    """The player's refusal for one typed source issue; no internal annotations enter the payload."""
    code, message = {
        "outside_our_rules": ("log_outside_our_rules", "The recorded moves do not follow the rules used for reviews."),
        "missing_information": ("log_missing_information", "The log is missing information needed to review this seat."),
        "hand_not_rebuilt": ("log_hand_not_rebuilt", "A hand in the log could not be reconstructed."),
        "ambiguous_record": ("log_ambiguous_record", "The log does not say which discard a call took."),
    }[reason]
    if detail == "kuikae":
        code, message = "log_kuikae", "The recorded discard after a call is kuikae, which is not allowed in reviews."
    return PlayerError(code, message)


def reviewed_refusal(game: TenhouGame, seat: int, reviewed: ReviewedGame, *, library) -> PlayerError | None:
    """Read the review's own reasons; replay only an already refused move to name host-confirmed kuikae."""
    for issue in reviewed.issues:
        if issue.reason in ("hand_not_rebuilt", "ambiguous_record"):
            return viewer_refusal(issue.reason, issue.detail)
    for decision in reviewed.decisions:
        if decision.reason is not None:
            detail = None
            if decision.reason == "outside_our_rules":
                detail = next((issue.detail for issue in check_review(game, seat, library = library)
                               if issue.reason == decision.reason and issue.contains(decision.at)), None)
            return viewer_refusal(decision.reason, detail)
    return None


def review_payload(game: TenhouGame, seat: int, mode: str, reviewed: ReviewedGame, results: list,
                   *, bot_name: str, scoring: Scoring | None, miai_seats: list[int]) -> dict:
    """What the page reads: the game as events, each hand's result as the log states it (its wins with
    their yaku, fu, han and points, or its draw), every decision of the seat, and the totals. Each decision is judged
    once, by the Riichi runtime at the model's own precision, and stored as judged with its totals and with the probabilities
    it was judged on, so rejudging reads the original chances. When the likeliest option is a riichi, chi or pon,
    speculative_discards holds the discard choices after that move, with the same predictions as other options."""

    def written(option: Option) -> dict:
        return dict(event = option.event, p = option.probability,
                    classes = quantized(option.classes, 32) if option.classes else [],
                    reward = None if scoring is None or option.reward is None else round(100 * scoring.pt(option.reward)))

    summary = summarize(reviewed.decisions)
    return dict(
        format = FORMAT, bot_name = bot_name, **finish_scoring(scoring), names = list(game.names), seat = seat, miai_seats = checked_miai_seats(len(game.names), miai_seats),
        mode = mode, east = game.east, events = game.events, results = results,
        decisions = [dict(
            at = item.at, played = item.played, matched = item.matched, bad = item.bad,
            options = [written(option) for option in item.options],
            speculative_discards = [written(option) for option in item.speculative_discards],
        ) for item in reviewed.decisions],
        tiles = [dict(at = at, tiles = [dict(pai = tile.pai, seats = quantized_seats(len(game.names), tile.seats)) for tile in table])
                 for at, table in reviewed.tiles],
        summary = dict(decisions = summary.decisions, matched = summary.matched, bad = summary.bad),
    )


@dataclass
class SimulationJob:
    """A review's hand played on by Miai from a point (``branches.Simulator``), then reviewed from the same seat."""

    id: str
    bot: str
    review: str  # the review whose hand it plays on
    events: list[dict]  # that review's game, to the end of the hand
    east: bool
    seat: int
    mode: str
    at: int
    deal: dict[str, list[int]]
    belief: str
    client: str | None
    started: float | None = None
    game: TenhouGame | None = None  # the simulated game, once played
    source: str = SIMULATION

    def run(self, desk: ReviewContext, *, record_id: str) -> dict:
        log_json, branch = desk.simulator(self.events, self.at, self.deal, self.belief, self.bot, self.east,
                                         job_id = self.id, record_id = record_id)
        self.game = read_game(log_json)
        simulated = time.monotonic()
        reviewed = desk.reviewer(self.game, self.seat, self.bot)
        refusal = reviewed_refusal(self.game, self.seat, reviewed, library = desk.library)
        if refusal is not None:
            raise refusal
        log.info("Simulation %s: played in %.1f s, reviewed in %.1f s.", self.id, simulated - self.started,
                 time.monotonic() - simulated)
        payload = review_payload(self.game, self.seat, self.mode, reviewed, recorded_results(log_json),
                                 bot_name = f"Miai {self.bot}", scoring = desk.library.scoring(len(self.game.names), self.bot),
                                 miai_seats = list(range(len(self.game.names))))
        # The public offset is relative to the simulated hand. Keep the source game's offset for replay.
        payload["branch"] = dict(branch, review = self.review, source_at = self.at)
        return payload

    def estimate(self, pace: float) -> float:
        return pace * len(self.events) * SIMULATION_PACE
