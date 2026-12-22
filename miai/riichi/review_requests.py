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
"""Review request shapes, ids and admission facts, without inference imports."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
import re
from urllib.parse import SplitResult, parse_qs

from fastapi import HTTPException

from riichi_runtime.game.table_rules import tenhou_table

from miai.riichi.messages import EditReview, ReviewRun
from miai.riichi.modes import bot_for
from miai.riichi.frames import ReviewFrame
from miai.server.database import Database
from miai.server.errors import PlayerError, player_http_error


STALL_SECONDS = 1800  # far past any review's length: a job running this long has stuck


TENHOU, MAJSOUL, PASTED, TABLE = "tenhou", "majsoul", "pasted", "table"
# A pasted export can also carry the source of a previously read link.
IMPORT_SOURCES = (PASTED, TENHOU, MAJSOUL)


SIMULATION = "simulation"  # a review's hand played on by Miai from a point (branches.py)


EDITED = "edited"  # a seat's own view, edited on the page (edits.py)


MAX_ANALYSIS_EVENTS = 8000
PACE_CEILING = 0.03


def check_analysis_size(events: int, *, multiplier: int = 1) -> None:
    if events * multiplier > MAX_ANALYSIS_EVENTS:
        raise PlayerError("log_too_long", "The record is too long to analyse. Choose a shorter record.")


SIMULATION_PACE = 3  # a simulation takes about this many reviews' time: four seats play the hand, then the review


ORIGINS_KEPT = 4096  # links read lately, whose reviews name them; a review follows its link within minutes


PACE = 0.009  # seconds a review takes per event of its game, until this process has timed its own
PACE_RUNS = 5  # completed review timings retained for the median seconds per event


UNREAD_EVENTS = 800  # about a hanchan: the estimate until its worker reads the recorded log


REVIEW_SLOW_FACTOR = 2.0


def source_of(log_json: dict) -> str:
    """Where a tenhou.net/6 log came from, as far as it says itself: Mahjong Soul's converted records name their room
    雀魂…, and a log this server did not hand out was pasted in."""

    rule = log_json.get("rule")
    return MAJSOUL if isinstance(rule, dict) and str(rule.get("disp", "")).startswith("雀魂") else PASTED


class LogOrigins:
    """Recently imported logs, shared between the fetch worker and every gateway generation."""

    def __init__(self, database: Database, limit: int = ORIGINS_KEPT) -> None:
        self.database, self.limit = database, limit
        with database.connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS log_origins (digest TEXT PRIMARY KEY, source TEXT NOT NULL)")

    @staticmethod
    def _key(log_json: dict) -> str:
        return hashlib.sha256(json.dumps(log_json.get("log"), sort_keys = True, ensure_ascii = False).encode("utf-8")).hexdigest()

    def note(self, log_json: dict, source: str) -> None:
        digest = self._key(log_json)
        with self.database.write_transaction() as conn:
            conn.execute("INSERT OR REPLACE INTO log_origins (digest, source) VALUES (?, ?)", (digest, source))
            conn.execute("""DELETE FROM log_origins WHERE rowid <=
                (SELECT rowid FROM log_origins ORDER BY rowid DESC LIMIT 1 OFFSET ?)""", (self.limit,))

    def of(self, log_json: dict) -> str:
        with self.database.connection() as conn:
            row = conn.execute("SELECT source FROM log_origins WHERE digest = ?", (self._key(log_json),)).fetchone()
        return source_of(log_json) if row is None else row["source"]


def _digest(named: dict) -> str:
    canonical = json.dumps(named, sort_keys = True, ensure_ascii = False, separators = (",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


# Tenhou result labels, also written in romaji or English by Mahjong Soul exporters.
# Read the stated outcome before asking legal actions to resolve omissions.
_ENDINGS = {
    "ryuukyoku": "流局", "ryukyoku": "流局", "ryūkyoku": "流局", "exhaustive draw": "流局",
    "nagashi mangan": "流し満貫", "mangan at draw": "流し満貫",
    "kyuushu kyuuhai": "九種九牌", "nine terminal abortion": "九種九牌",
    "suufon renda": "四風連打", "four wind abortion": "四風連打",
    "suucha riichi": "四家立直", "four riichi abortion": "四家立直",
    "suukaikan": "四槓散了", "four kan abortion": "四槓散了",
    "sanchahou": "三家和了", "three ron abortion": "三家和了", "三家和": "三家和了",
}


def _recorded_hand(hand: object) -> object:
    result = recorded_result(hand)
    if not result or not isinstance(result[0], str):
        return hand
    head = result[0].strip()
    label = _ENDINGS.get(" ".join(head.casefold().split()), head)
    return [*hand[:-1], [label, *result[1:]]]


def recorded_fields(log: dict) -> dict:
    """Group flat results and interpret exporter labels without modifying the submitted log."""
    def fields(entry):
        if isinstance(entry, list):
            for end in (13, 16):
                if len(entry) > end and isinstance(entry[end], str):
                    return [*entry[:end], entry[end:]]
        return entry

    if not isinstance(log.get("log"), list):
        return log.copy()
    return dict(log, log = [_recorded_hand(fields(entry)) for entry in log["log"]])


def recorded_result(hand: object) -> list:
    """Return the result after three or four seat slots, or an empty list for an unfinished hand."""
    if isinstance(hand, list) and len(hand) in (14, 17) and isinstance(hand[-1], list):
        return hand[-1]
    return []


def review_players(request: ReviewRun | EditReview) -> int | None:
    """Use the same table for model selection and recovery of prepared frames."""
    if isinstance(request, EditReview):
        return len(request.events[1]["scores"])
    rules = tenhou_table(recorded_fields(request.log))
    return rules.players if rules is not None else None


def recorded_bot(log_json: dict, mode: str, seat: int) -> str | None:
    """An unreadable deal has no selected bot. Prepare owns its durable refusal."""
    rules = tenhou_table(recorded_fields(log_json))
    if rules is None:
        return None
    if seat not in rules.seats:
        raise PlayerError("invalid_request", "Choose a seat in this game.")
    return None if mode == "custom" else bot_for(rules.players, mode)


def review_id(request: ReviewRun, model: str | None) -> str:
    log = request.log
    values = recorded_bot(log, request.mode, request.seat)
    return _digest({"log": log.get("log"), "rule": log.get("rule"), "name": log.get("name"),
                    "seat": request.seat, "mode": request.mode, "values": values, "model": model,
                    "miai_seats": request.miai_seats})


def simulation_id(review: str, at: int, deal: dict[str, list[int]], belief: str, model: str) -> str:
    """The review of a simulation: the review it branches, the point, the sampled deal, the belief and the model."""

    return _digest({"simulate": review, "at": at, "deal": deal, "belief": belief, "model": model})


def game_id(log_json: dict) -> str:
    """The game a log is, whichever seat or mode a review of it takes."""

    return _digest({"log": log_json.get("log"), "rule": log_json.get("rule"), "name": log_json.get("name")})


MAJSOUL_SHARE_HOST = "game.maj-soul.com"
MAJSOUL_HOSTS = (MAJSOUL_SHARE_HOST, "game.maj-soul.net", "game.mahjongsoul.com", "mahjongsoul.game.yo-star.com")
SHARE_HOSTS = "|".join(re.escape(host) for host in ("tenhou.net", "www.tenhou.net", *MAJSOUL_HOSTS))
WEB_ADDRESS = re.compile(rf"(?:https?://|(?<![\w./])(?=(?:{SHARE_HOSTS})/))[^\s\"'<>，。、；！？（）「」【】]+")


def majsoul_paipu(url: SplitResult) -> str:
    """Keep the opaque share value, including the original viewing seat and anonymity flags."""
    query = parse_qs(url.query or url.fragment.lstrip("?"))
    return query.get("paipu", [""])[0]


def link_in(text: str) -> str:
    """The link pasted text holds: its first web address, else the text itself (a bare Tenhou log id)."""

    found = WEB_ADDRESS.search(text)
    if not found:
        return text.strip()
    link = found.group(0)
    return link if re.match(r"https?://", link) else f"https://{link}"


STATUS = {"human_check_failed": 403, "log_not_found": 404, "review_not_found": 404, "review_queue_full": 429, "review_limit": 429,
          "log_fetch_failed": 502, "log_fetch_busy": 503, "report_limit": 429,
          "log_fetch_quota": 503, "log_fetch_resting": 503, "link_limit": 429, "room_not_found": 404, "invalid_token": 403, "tables_full": 503, "service_unavailable": 503, "seat_limit": 429, "game_not_finished": 409,
          "branch_unavailable": 400}


def check_point(events: list[dict], at: int) -> None:
    """A point of a review's game a branch starts from (``wire.BranchRequest``), validated once, at the route, before
    opening a table or queuing a simulation."""

    ReviewFrame.read(events, at).record


def refused(error: PlayerError) -> HTTPException:
    headers = {"Retry-After": "5"} if error.code == "log_fetch_busy" else None
    return player_http_error(STATUS.get(error.code, 400), error.code, error.message, headers = headers)


@dataclass
class LinkCounters:
    """What the link and review endpoints met since this process started."""

    refused: Counter = field(default_factory = Counter)  # links refused, by (code, site)
    queue_full: int = 0  # reviews turned away with the queue full
