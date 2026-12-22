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
"""Pure action-history decisions and hourly statistics from the request store."""

from __future__ import annotations

import asyncio
import time
from collections import Counter, OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from miai.requests.store import RequestStore, day_of
from miai.server.faults import Faults, place_of

HOUR = 3600
DAY = 24 * HOUR
PLAYER_IDLE_SECONDS = 300.0
# The entries a player's queries come by, their records in one form. The second is Riichi's alone.
QUERY_ROUTES = ("/api/act/batch", "/api/act/options")
FOLLOW_DELAY_SECONDS = 180


class InvalidInfosetError(ValueError):
    """The supplied input is not a canonical active-player history."""


class FollowHistory(Protocol):
    lookback_seconds: int

    def parse(self, raw: Any) -> Any: ...
    def starts_game(self, update: Any) -> bool: ...
    def resent(self, previous: Any, update: Any) -> bool: ...
    def followed(self, previous: Any, answer: Any, update: Any, start: Any) -> bool | None: ...


@dataclass(frozen = True)
class FollowReport:
    since: float
    until: float
    records: int
    queries: int
    observed: int
    answered: int
    followed: int
    departed: int
    unclassified: int

    def counts(self) -> dict[str, int | None]:
        if not self.observed:
            return dict(answered = None, followed = None, departed = None)
        return dict(answered = self.answered, followed = self.followed, departed = self.departed)


@dataclass
class _Previous:
    t: float
    update: Any
    answer: Any


def follow_report(records: Iterable[dict], history: FollowHistory, *, since: float, until: float,
                  idle_seconds: float = PLAYER_IDLE_SECONDS) -> FollowReport:
    """Count eligible answers and classify adjacent queries in [since, until).

    Missing request bodies invalidate every chain: their player identities are
    unobservable. An observed per-player error invalidates only that player.
    Context-only lookback records can establish a start, never a scored pair.
    Answer totals exclude starts and resends, matching the classified population.
    RequestStore supplies date files in order; each player's next query waits
    for its answer, so classify its file-ordered observations as they arrive.
    No query rows or projections are retained after this pass returns.
    """

    previous: OrderedDict[str, _Previous] = OrderedDict()
    starts: dict[str, Any] = {}
    followed = departed = unclassified = queries = record_count = observed = answered = 0
    for record in records:
        record_count += 1
        if record["route"] not in QUERY_ROUTES or record["t"] >= until:
            continue
        cutoff = record['t'] - idle_seconds
        while previous:
            player = next(iter(previous))
            if previous[player].t >= cutoff:
                break
            previous.pop(player)
            starts.pop(player, None)
        request = record.get("request")
        response = record.get("response")
        batch = request.get('queries') if isinstance(request, dict) else None
        if (not isinstance(batch, list) or any(not isinstance(query, dict) or type(query.get("player")) is not str
                                              for query in batch)):
            previous.clear()
            starts.clear()
            unclassified += int(record["t"] >= since)
            continue
        answers = response.get('answers') if isinstance(response, dict) else None
        if not isinstance(answers, list):
            answers = []
        answers = [answer for answer in answers if isinstance(answer, dict) and type(answer.get("player")) is str]
        by_player = {answer["player"]: answer for answer in answers}
        answer_counts = Counter(answer["player"] for answer in answers)
        query_counts = Counter(query["player"] for query in batch)
        for query in batch:
            player = query["player"]
            inside = record["t"] >= since
            queries += int(inside)
            answer = by_player.get(player)
            if (record["status"] != 200 or answer is None or answer_counts[player] != 1 or query_counts[player] != 1
                    or answer.get("error") is not None or answer.get("action") is None or "input" not in query):
                previous.pop(player, None)
                starts.pop(player, None)
                unclassified += int(inside)
                continue
            try:
                update = history.parse(query["input"])
                is_start = history.starts_game(update)
            except InvalidInfosetError:
                previous.pop(player, None)
                starts.pop(player, None)
                unclassified += int(inside)
                continue
            observed += int(inside)
            old = previous.get(player)
            if old is not None and history.resent(old.update, update):
                previous[player] = _Previous(record["t"], update, answer["action"])
                previous.move_to_end(player)
                continue  # A resend is an observation, but never a scored decision.
            if is_start:
                starts[player] = update
            elif inside:
                answered += 1
                if old is None or old.t < since:
                    unclassified += 1
                else:
                    try:
                        result = history.followed(old.update, old.answer, update, starts.get(player))
                    except InvalidInfosetError:
                        result = None
                    if result is None:
                        unclassified += 1
                    elif result:
                        followed += 1
                    else:
                        departed += 1
            previous[player] = _Previous(record["t"], update, answer["action"])
            previous.move_to_end(player)
    return FollowReport(since, until, record_count, queries, observed, answered, followed, departed, unclassified)


@dataclass(frozen = True)
class CallReport:
    hourly: list[dict[str, float]]
    addresses: int

    def counts(self) -> dict:
        return dict(calls = sum(item["calls"] for item in self.hourly), addresses = self.addresses)


class CallHistory:
    """Tail the same stream as follow classification, keeping counts and distinct addresses by UTC hour."""

    def __init__(self, store: RequestStore, game: str) -> None:
        self.store, self.stream = store, f"{game}.act"
        self.offsets: dict[str, int] = {}
        self.hours: dict[int, Counter[str]] = {}

    def read(self, now: float) -> CallReport | None:
        current = int(now // HOUR) * HOUR
        since = current + HOUR - DAY
        first = day_of(since)
        offsets = {k: v for k, v in self.offsets.items() if k.split("/", 1)[0] >= first}
        additions: dict[int, Counter[str]] = {}
        for row, key, offset in self.store.tails(since, now, self.offsets, stream = self.stream):
            offsets[key] = offset
            if row["t"] < since or row["route"] not in QUERY_ROUTES or "query_count" not in row:
                continue
            hour = int(row["t"] // HOUR) * HOUR
            additions.setdefault(hour, Counter())[row["address"]] += row["query_count"]

        # Commit the cursor only after reading every complete line. A failed scan retries the same suffix.
        self.hours = {hour: counts for hour, counts in self.hours.items() if hour >= since}
        for hour, counts in additions.items():
            self.hours.setdefault(hour, Counter()).update(counts)
        self.offsets = offsets
        hours = sorted(hour for hour in self.hours if hour <= current)
        if not hours:
            return None
        return CallReport([dict(t = hour, calls = sum(self.hours[hour].values())) for hour in hours],
                          len({address for hour in hours for address in self.hours[hour]}))


class FollowStats:
    """One background computation per UTC hour; serving reads only its last completed report."""

    def __init__(self, store: RequestStore, game: str, history: FollowHistory, *,
                 idle_seconds: float = PLAYER_IDLE_SECONDS, clock: Callable[[], float] = time.time) -> None:
        self.store = store
        self.game = game
        self.history = history
        self.clock = clock
        self.idle_seconds = idle_seconds
        self._report: FollowReport | None = None
        self.calls: CallReport | None = None

    async def run_calls(self, *, faults: Faults, interval: float) -> None:
        history = CallHistory(self.store, self.game)
        while True:
            try:
                self.calls = await asyncio.to_thread(history.read, self.clock())
            except Exception as error:
                faults.record("action_calls_failed", f"{type(error).__name__}: {error}",
                              evidence = dict(game = self.game), place = place_of(error))
            await asyncio.sleep(interval)

    def report(self) -> FollowReport | None:
        return self._report

    def compute(self, until: float) -> FollowReport:
        since = until - DAY
        rows = self.store.records(since - self.history.lookback_seconds, until,
                                  stream = f"{self.game}.act")
        return follow_report(rows, self.history, since = since, until = until, idle_seconds = self.idle_seconds)

    async def refresh(self) -> FollowReport:
        until = int(self.clock() // HOUR) * HOUR
        report = await asyncio.to_thread(self.compute, until)
        self._report = report
        return report

    async def run(self, *, faults: Faults) -> None:
        next_at = int(self.clock() // HOUR) * HOUR + FOLLOW_DELAY_SECONDS
        while True:
            await asyncio.sleep(max(0., next_at - self.clock()))
            until = int(self.clock() // HOUR) * HOUR
            try:
                await self.refresh()
            except Exception as error:
                faults.record('action_follow_failed', f'{type(error).__name__}: {error}; window {until - DAY}:{until}',
                    evidence = dict(game = self.game, since = until - DAY, until = until,
                                    lookback_seconds = self.history.lookback_seconds), place = place_of(error))
            next_at = until + HOUR + FOLLOW_DELAY_SECONDS
