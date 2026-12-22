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
"""Read recorded Riichi facts, without replacing them with a native game replay.

tenhou.net/6 does not timestamp individual indicators. Its service/rule metadata
supplies that ordering only; stated scores, results and physical play stay recorded facts.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Iterator
import copy
from dataclasses import dataclass

from .recording import UnjudgedSpan
from .table_rules import TABLES, YONMA, TableRules, tenhou_deal, tenhou_table
from .mjai_tiles import call_action, tile_id, tile_type
from .tenhou_fields import (DRAWS, KAN_PLACEHOLDER, NAMES, SLOTS, TSUMOGIRI, WIN, TenhouLogError, UnsupportedTenhouLog,
                            dealer_draw, draw_payments, meld, name_for, names_for, playing_fields, validate_play,
                            win_details, winners_for)
from riichi_runtime.rules.errors import MahjongInputError

# A call's letter stands where the called tile lies in the meld, which says whom it came from
# (seats after the caller: 3 is the left seat, 2 across, 1 the right).
_SOURCE = {"c": {0: 3}, "p": {0: 3, 1: 2, 2: 1}, "m": {0: 3, 1: 2, 3: 1}}
_CALLS = {"c": "chi", "p": "pon", "m": "daiminkan"}
# Which call a table gives a discard several seats could take: a pon or a daiminkan before a chi.
_PRIORITY = {"m": 0, "p": 0, "c": 1}
_MAX_HAND_READINGS = 64


@dataclass(frozen = True)
class TenhouGame:
    names: tuple[str, ...]
    east: bool  # an East-only game
    red: bool  # played with red fives
    events: list[dict]
    rule: dict
    source: dict | None
    issues: tuple[UnjudgedSpan, ...]
    notes: tuple[dict, ...]


def final_scores(scores: list[int], kyotaku: int) -> list[int]:
    """The scores a game ends on: the riichi sticks left on the table go to the top, ties to the seat
    nearer the first dealer (seat 0 of a log)."""

    final = list(scores)
    final[min(range(len(scores)), key = lambda seat: (-scores[seat], seat))] += 1000 * kyotaku
    return final


def _kind(code: int) -> int:
    """The tile's kind, a red five's that of its plain five."""

    return 10 * (code - 50) + 5 if code > 50 else code


class _Hand:
    """One hand of the log, replayed in table order. ``scores`` and ``kyotaku`` end as the hand leaves them."""

    def __init__(self, entry: list, picks: tuple[int, ...], rule: dict, rules: TableRules):
        self.rules = rules
        validate_play(entry, rules)
        self.picks = picks
        self.immediate = bool(rule.get("ming_dora_immediately_open", False))
        self.choices: list[tuple[int, int]] = []  # at each discard several seats could take: the reading played, of how many
        (self.round, self.honba, self.kyotaku), scores, self.doras, self.uras = entry[:4]
        self.scores = list(scores)
        self.dealt = [list(entry[4 + 3 * seat]) for seat in self.rules.seats]
        self.hands = [Counter(hand) for hand in self.dealt]
        self.takes = [deque(entry[5 + 3 * seat]) for seat in self.rules.seats]
        self.moves = [deque(entry[6 + 3 * seat]) for seat in self.rules.seats]
        self.result = entry[-1]
        self.ending_unreadable = False
        self.dealer = self.round % SLOTS
        self.events: list[dict] = []
        self.pons: list[dict[int, list[int]]] = [{} for _ in self.rules.seats]
        self.riichi = [False] * self.rules.players
        self.drawn: list[int | None] = [None] * self.rules.players
        self.folded = False
        self.placeholders = []
        self.foreign_result = self.result


    def play(self) -> list[dict]:
        actor, draw = self.dealer, True
        while True:
            if draw:
                self._draw(actor)
            if not self.moves[actor]:
                break
            move = self.moves[actor].popleft()
            if move == "f44" and self.rules.kita:
                self._take(actor, [44])
                self.events.append(dict(type = "kita", actor = actor, pai = "N"))
                self.drawn[actor] = None
                if not any(self.takes) and not any(self.moves):
                    break
                draw = True
                continue
            if isinstance(move, str) and ("a" in move or "k" in move):
                self._record_kan(actor, move)
                if not any(self.takes) and not any(self.moves):
                    break  # possibly chankan; the rules must allow it
                draw = True
                continue
            if isinstance(move, str):
                letter, _, tiles = meld(move)
                if letter != "r" or len(tiles) != 1:
                    raise TenhouLogError(f"Not a discard: {move!r}.")
                self.events.append(dict(type = "reach", actor = actor))
                self.riichi[actor] = True
                move = tiles[0]
            tile = self._discard(actor, move)
            if not any(self.takes) and not any(self.moves):
                break
            caller = self._caller(actor, tile)
            if caller is not None:
                draw = self._call(caller, actor, tile)
                actor = caller
            else:
                actor, draw = (actor + 1) % self.rules.players, True
                if not self.takes[actor]:
                    break
        for seat in self.rules.seats:
            if self.takes[seat] or self.moves[seat]:
                raise TenhouLogError(f"Seat {seat} has play left when the hand stops.")
        return self.events

    def _record_kan(self, actor: int, move: str) -> None:
        letter, _, tiles = meld(move)
        if len(tiles) != 4 or len({_kind(code) for code in tiles}) != 1:
            raise TenhouLogError(f"Not a kan: {move!r}.")
        kind = _kind(tiles[0])
        if letter == "a":
            self._take(actor, tiles)
            event = dict(type = "ankan", actor = actor, consumed = names_for(tiles))
        elif letter == "k" and kind in self.pons[actor]:
            pon = self.pons[actor].pop(kind)
            added = list((Counter(tiles) - Counter(pon)).elements())
            if len(added) != 1:
                raise TenhouLogError(f"The kan {move!r} does not extend the pon {names_for(pon)}.")
            self._take(actor, added)
            event = dict(type = "kakan", actor = actor, pai = name_for(added[0]), consumed = names_for(pon))
        else:
            raise TenhouLogError(f"Seat {actor} adds to a pon it does not have: {move!r}.")
        self.events.append(event)
        self.drawn[actor] = None


    def stated(self) -> list[dict]:
        """Project facts; this format leaves individual indicator timestamps unspecified."""
        raw = self.events
        self.turned, self.kan_dora_due = 1, False
        self.result_missing = False
        self.result_scores_known = False
        self.events = [dict(
            type = "start_kyoku", bakaze = "ESWN"[self.round // SLOTS], kyoku = self.round % SLOTS + 1,
            honba = self.honba, kyotaku = self.kyotaku, oya = self.dealer,
            dora_marker = name_for(self.doras[0]) if self.doras else "?",
            scores = list(self.scores), tehais = [names_for(hand) for hand in self.dealt])]
        declaring = None
        for at, event in enumerate(raw):
            kind, actor = event["type"], event["actor"]
            robbed = at == len(raw) - 1 and self._robbed(actor)
            if kind in ("dahai", "ankan") and self.kan_dora_due:
                self._turn_dora()
            self.events.append(event)
            if kind == "reach":
                declaring = actor
            elif kind == "dahai":
                if declaring == actor and not robbed:
                    self.scores = list(self.scores)
                    self.scores[actor] -= 1000
                    self.kyotaku += 1
                    self.events.append(dict(type = "reach_accepted", actor = actor, scores = list(self.scores)))
                declaring = None
            elif kind == "kita" and self.kan_dora_due and not robbed:
                self._turn_dora()
            elif kind == "ankan" and not robbed:
                self._turn_dora()
            elif kind in ("kakan", "daiminkan"):
                accepted = not robbed and at + 1 < len(raw) and raw[at + 1]["type"] == "tsumo"
                if self.kan_dora_due and accepted:
                    self._turn_dora()
                self.kan_dora_due = not robbed
                if self.immediate and accepted:
                    self._turn_dora()
        last = raw[-1] if raw else None
        if last is not None:
            actor = last["actor"]
            if last["type"] == "tsumo":
                self._end_turn(actor)
            elif last["type"] in ("dahai", "ankan", "kakan", "kita") and self._robbed(actor):
                tiles = last["consumed"] if last["type"] == "ankan" else [last["pai"]]
                tile = _CODES[tiles[0]] if len(set(tiles)) == 1 else None
                self._win(actor, tile)
            elif last["type"] == "dahai":
                self._drawn_hand(actor)
            else:
                self.result_missing = True
        else:
            self.result_missing = True
        if self.result_missing and not self.result_scores_known:
            self.scores = None
        self.events.append(dict(type = "end_kyoku"))
        return self.events

    # ----- play -----

    def _draw(self, actor: int) -> None:
        if not self.takes[actor]:
            raise TenhouLogError(f"Seat {actor} has no draw left.")
        code = self.takes[actor].popleft()
        if type(code) is not int:
            raise TenhouLogError(f"Seat {actor} calls {code!r} where it draws.")
        self.events.append(dict(type = "tsumo", actor = actor, pai = name_for(code)))
        self.hands[actor][code] += 1
        self.drawn[actor] = code

    def _take(self, seat: int, codes: list[int]) -> None:
        for code in codes:
            if self.hands[seat][code] <= 0:
                raise TenhouLogError(f"Seat {seat} plays {name_for(code)}, which it does not hold.")
            self.hands[seat][code] -= 1

    def _discard(self, actor: int, move: object) -> int:
        if move == TSUMOGIRI:
            if self.drawn[actor] is None:
                raise TenhouLogError(f"Seat {actor} discards its draw after a call.")
            tile = self.drawn[actor]
        elif type(move) is int and move != KAN_PLACEHOLDER:
            tile = move
        else:
            raise TenhouLogError(f"Not a discard: {move!r}.")
        drawn = move == TSUMOGIRI or (tile == self.drawn[actor] and self.hands[actor][tile] == 1)
        self._take(actor, [tile])
        self.events.append(dict(type = "dahai", actor = actor, pai = name_for(tile), tsumogiri = drawn))
        self.drawn[actor] = None
        return tile

    def _turn_dora(self) -> None:
        marker = name_for(self.doras[self.turned]) if self.turned < len(self.doras) else "?"
        self.events.append(dict(type = "dora", dora_marker = marker))
        self.turned += 1
        self.kan_dora_due = False

    def _caller(self, actor: int, tile: int) -> int | None:
        """The seat that calls this discard, if one does: of the seats whose next take is a call on it, and none (their
        call waiting for a later discard), the reading the picks name, else the table's priority (see the module's
        text)."""

        callers = []
        for seat in self.rules.seats:
            if seat == actor or not self.takes[seat] or not isinstance(self.takes[seat][0], str):
                continue
            letter, position, tiles = meld(self.takes[seat][0])
            if letter in _SOURCE and (seat + _SOURCE[letter].get(position, 0)) % SLOTS == actor and tiles[0] == tile \
                    and position in _SOURCE[letter]:
                callers.append((_PRIORITY[letter], seat))
        if not callers:
            return None
        options = [seat for _, seat in sorted(callers)] + [None]
        at = len(self.choices)
        pick = self.picks[at] if at < len(self.picks) else 0
        self.choices.append((pick, len(options)))
        return options[pick]

    def _call(self, caller: int, source: int, tile: int) -> bool:
        letter, _, tiles = meld(self.takes[caller].popleft())
        consumed = tiles[1:]
        if len(consumed) != (3 if letter == "m" else 2):
            raise TenhouLogError(f"Seat {caller} cannot legally call {tiles}.")
        try:
            call_action(_CALLS[letter], tile_id(name_for(tile)), [tile_id(name_for(code)) for code in consumed])
        except MahjongInputError as error:
            raise TenhouLogError(str(error)) from None
        self._take(caller, consumed)
        self.events.append(dict(type = _CALLS[letter], actor = caller, target = source, pai = name_for(tile),
                                consumed = names_for(consumed)))
        self.drawn[caller] = None
        if letter == "p":
            self.pons[caller][_kind(tile)] = tiles
        if letter == "m":
            if self.moves[caller] and self.moves[caller][0] == KAN_PLACEHOLDER:
                self.moves[caller].popleft()
            else:
                self.placeholders.append((caller, len(self.events) - 1))
        return letter == "m"


    # ----- the end of the hand -----

    def _winners(self) -> list[tuple[int, int, list[int] | None]]:
        winners = winners_for(self.result, self.rules)
        if winners is None:
            self.ending_unreadable = True
            return []
        return winners

    def _robbed(self, actor: int) -> bool:
        """Whether the hand ends in a ron on what ``actor`` just played."""

        winners = self._winners()
        return (not self.moves[actor] and bool(winners)
                and all(source == actor != winner for winner, source, _ in winners))

    def _end_turn(self, actor: int) -> None:
        winners = self._winners()
        if winners and all(winner == source == actor for winner, source, _ in winners):
            self._win(actor, self.drawn[actor])
        elif winners:
            self.result_missing = self.ending_unreadable = True
        elif (isinstance(self.result, list) and self.result and isinstance(self.result[0], str)
              and DRAWS.get(self.result[0]) == "kyuushu"):
            self._settle_draw("kyuushu", actor)
        else:
            self.result_missing = True

    def _win(self, source: int, tile: int | None) -> None:
        winners = self._winners()
        metadata = []
        for details in self.result[2::2]:
            try:
                metadata.append(win_details(details))
            except TenhouLogError:
                metadata.append(None)
        try:
            uras = names_for(self.uras)
        except (TenhouLogError, TypeError):
            uras = None
        payments_known = all(delta is not None for _, _, delta in winners)
        complete = (payments_known and all(item is not None for item in metadata) and uras is not None
                    and (not any(self.riichi[winner] for winner, _, _ in winners) or len(uras) >= self.turned))
        scores = list(self.scores)
        if payments_known:
            for _, _, delta in winners:
                scores = [score + change for score, change in zip(scores, delta, strict = True)]
        if not complete:
            self.result_missing = True
        for (winner, target, delta), details in zip(winners, metadata, strict = True):
            event = dict(type = "hora", actor = winner, target = target)
            if tile is not None:
                event["pai"] = name_for(tile)
                hand = Counter(self.hands[winner])
                if winner == target:
                    hand[tile] -= 1
                if all(count >= 0 for count in hand.values()):
                    event["tehai"] = names_for(sorted(hand.elements()))
            else:
                event["pai"] = "?"
                self.result_missing = True
            if delta is not None:
                event["deltas"] = delta
            if payments_known:
                event["scores"] = list(scores)
            if details is not None:
                event.update(details)
            if uras is not None:
                event["ura_markers"] = uras if self.riichi[winner] else []
            self.events.append(event)
        self.scores, self.kyotaku = scores if payments_known else None, 0
        self.result_scores_known = payments_known

    def _drawn_hand(self, actor: int) -> None:
        if not isinstance(self.result, list) or not self.result or not isinstance(self.result[0], str):
            self.result_missing = True
            return
        reason = DRAWS.get(self.result[0])
        if reason is None or reason == "kyuushu":
            self.result_missing = True
            return
        self._settle_draw(reason, actor)

    def _shown(self, reason: str, actor: int, deltas: list[int]) -> list[bool] | None:
        """The seats whose hands the draw lays face up, where the log says which (Mahjax's and mjx's reveals):
        an exhaustive draw's tenpai hands, every hand at four riichi, the three ron hands at three rons, the
        declarer's at nine terminals and none at four winds or four kans. A nagashi mangan's tenpai hands are
        not named by its payments, and a plain 流局 without payments is all or none tenpai."""

        if reason == "exhaustive":
            if any(deltas):
                return [delta > 0 for delta in deltas]
            if self.result[0] in ("全員聴牌", "全員不聴"):
                return [self.result[0] == "全員聴牌"] * self.rules.players
            return None
        if reason == "four_riichis":
            return [True] * self.rules.players
        if reason == "three_rons":
            return [seat != actor for seat in self.rules.seats]
        if reason == "kyuushu":
            return [seat == actor for seat in self.rules.seats]
        if reason in ("four_winds", "four_kans"):
            return [False] * self.rules.players
        return None

    def _settle_draw(self, reason: str, actor: int) -> None:
        delta = draw_payments(self.result, reason, self.rules)
        event = dict(type = "ryukyoku", reason = reason)
        if delta is not None:
            self.result_scores_known = True
            self.scores = [score + change for score, change in zip(self.scores, delta, strict = True)]
            event.update(deltas = list(delta), scores = list(self.scores))
            shown = self._shown(reason, actor, delta)
            if shown is not None:
                event["tehais"] = [names_for(sorted(self.hands[seat].elements())) if seen else None
                                   for seat, seen in enumerate(shown)]
        else:
            self.result_missing = True
        self.events.append(event)


# ----- writing a game -----

_CODES = {name: code for code, name in NAMES.items()}
_HEADS = {"nagashi": "流し満貫", "kyuushu": "九種九牌", "four_winds": "四風連打", "four_riichis": "四家立直",
          "three_rons": "三家和了", "four_kans": "四槓散了"}
# Where a call's letter stands, by the seat the tile came from (seats after the caller): the inverse of _SOURCE.
_PLACE = {letter: {source: place for place, source in places.items()} for letter, places in _SOURCE.items()}


def _code(name: str) -> int:
    if name not in _CODES:
        raise ValueError(f"Not a face-up tile: {name!r}.")
    return _CODES[name]


def _meld_order(code: int) -> float:
    """Where a tile stands among a meld's own tiles: in tile order, a red five (51, 52, 53) after its suit's plain five."""

    return 10 * (code - 50) + 5.5 if code in (51, 52, 53) else code


def _own_digits(names) -> list[str]:
    """A meld's own tiles as Tenhou writes them (``p252552``, not ``p255225``): its viewer knows a meld only by that
    spelling."""

    return [str(code) for code in sorted((_code(name) for name in names), key = _meld_order)]


def _win_entry(event: dict) -> list:
    """``[deltas, [winner, from, pao, points, *yaku]]`` of one complete ``hora``."""

    winner = event["actor"]
    texts = [f"{name}({han}飜)" if han is not None else f"{name}(役満)" for name, han in event["yaku"]]
    pao = winner if event["pao"] is None else event["pao"]
    return [list(event["deltas"]), [winner, event["target"], pao, event["points"], *texts]]


def _draw_entry(event: dict) -> list:
    """The result entry of one complete ``ryukyoku``, headed as Tenhou heads it."""

    reason, deltas = event["reason"], list(event["deltas"])
    if reason == "exhaustive":
        tenpai = sum(hand is not None for hand in event["tehais"])
        head = "全員聴牌" if tenpai == len(deltas) else "全員不聴" if tenpai == 0 else "流局"
        return [head, deltas]
    if reason == "nagashi":
        return [_HEADS[reason], deltas]
    if any(deltas):
        raise ValueError(f"An abortive draw ({reason}) moves points: {deltas}.")
    return [_HEADS[reason]]


def hand_results(events: list[dict]) -> list[list]:
    """The tenhou.net/6 result entry of every hand ``events`` finish, in the events' own seats.

    ``events`` are complete MJAI events (``live_table.MahjongLiveTable``'s,
    with each win's ``yaku``, ``points``, ``pao`` and each draw's ``reason``,
    ``deltas`` and ``tehais``), from ``start_game`` to anywhere: a hand counts
    once its ``end_kyoku`` is in them. A win's entry is ``["和了", deltas,
    [winner, from, pao, points, *yaku], ...]`` (one pair per winner, ``pao``
    the winner's own seat when nobody is liable); a draw's is its head and,
    for an exhaustive draw or nagashi mangan, its deltas.
    """

    results, wins, draw = [], [], None
    for event in events:
        kind = event["type"]
        if kind == "start_kyoku":
            wins, draw = [], None
        elif kind == "hora":
            wins += _win_entry(event)
        elif kind == "ryukyoku":
            draw = _draw_entry(event)
        elif kind == "end_kyoku":
            if bool(wins) == (draw is not None):
                raise ValueError("A hand ends with exactly one of wins or a draw.")
            results.append([WIN, *wins] if wins else draw)
    return results


class _HandWriter:
    """One hand's tenhou.net/6 entry, written from its complete events in the log's seats."""

    def __init__(self, start: dict, first: int, rules: TableRules):
        self.rules = rules
        self.first = first
        rounds = "ESWN".index(start["bakaze"]) * SLOTS + start["kyoku"] - 1
        if self.seat(start["oya"]) != rounds % SLOTS:
            raise ValueError(f"The dealer of {start['bakaze']}{start['kyoku']} is not seat {start['oya']}.")
        self.head = [[rounds, start["honba"], start["kyotaku"]], self.ledger(start["scores"]),
                     [_code(start["dora_marker"])]]
        self.uras: list[int] = []
        self.dealt = self.seated([[_code(name) for name in hand] for hand in start["tehais"]])
        self.takes = [[] for _ in self.rules.seats]
        self.moves = [[] for _ in self.rules.seats]
        self.declared = [False] * self.rules.players
        self.pons: list[dict[str, tuple[int, list[str]]]] = [{} for _ in self.rules.seats]

    def seat(self, seat: int) -> int:
        return (seat - self.first) % self.rules.players

    def seated(self, values: list) -> list:
        return [values[(self.first + seat) % self.rules.players] for seat in self.rules.seats]

    def ledger(self, values: list) -> list:
        return self.seated(values) + [0] * (SLOTS - self.rules.players)

    def _call(self, event: dict, letter: str) -> str:
        actor, source = self.seat(event["actor"]), self.seat(event["target"])
        place = _PLACE[letter].get((source - actor) % SLOTS)
        if place is None:
            raise ValueError(f"A {event['type']} by seat {event['actor']} on seat {event['target']}'s tile.")
        parts = _own_digits(event["consumed"])
        parts.insert(place, f"{letter}{_code(event['pai'])}")
        if letter == "p":
            self.pons[actor][event["pai"].rstrip("r")] = (place, parts)
        return "".join(parts)

    def write(self, event: dict) -> None:
        kind = event["type"]
        actor = self.seat(event["actor"]) if "actor" in event else None
        if kind == "tsumo":
            self.takes[actor].append(_code(event["pai"]))
        elif kind == "reach":
            self.declared[actor] = True
        elif kind == "dahai":
            move = TSUMOGIRI if event["tsumogiri"] else _code(event["pai"])
            if self.declared[actor]:
                move, self.declared[actor] = f"r{move}", False
            self.moves[actor].append(move)
        elif kind in ("chi", "pon", "daiminkan"):
            self.takes[actor].append(self._call(event, {"chi": "c", "pon": "p", "daiminkan": "m"}[kind]))
            if kind == "daiminkan":
                self.moves[actor].append(KAN_PLACEHOLDER)
        elif kind == "kita":
            self.moves[actor].append("f44")
        elif kind == "ankan":
            *rest, last = _own_digits(event["consumed"])
            self.moves[actor].append("".join(rest) + f"a{last}")
        elif kind == "kakan":
            # The added tile goes beside the called one, the letter turned from p to k.
            place, parts = self.pons[actor].pop(event["pai"].rstrip("r"))
            parts = list(parts)
            parts[place] = f"k{_code(event['pai'])}{parts[place][1:]}"
            self.moves[actor].append("".join(parts))
        elif kind == "dora":
            self.head[2].append(_code(event["dora_marker"]))
        elif kind == "hora" and "ura_markers" in event and event["ura_markers"]:
            self.uras = [_code(name) for name in event["ura_markers"]]

    def seated_result(self, result: list) -> list:
        """Rotate a live table settlement into log seats."""

        if result[0] == WIN:
            body = []
            for deltas, (winner, source, pao, *texts) in zip(result[1::2], result[2::2]):
                body += [self.ledger(deltas), [self.seat(winner), self.seat(source), self.seat(pao), *texts]]
            return [WIN, *body]
        if len(result) > 1:
            return [result[0], self.ledger(result[1])]
        return result

    def entry(self, result: list) -> list:
        """The hand's 17 fields, ending with the result in log seats."""
        seats = [field for seat in self.rules.seats for field in (self.dealt[seat], self.takes[seat], self.moves[seat])]
        seats.extend([] for _ in range(3 * (SLOTS - self.rules.players)))
        return [*self.head, self.uras, *seats, result]


def _written_hands(events: list[dict], first: int, rules: TableRules) -> Iterator[_HandWriter]:
    writer = None
    for event in events[1:-1]:
        if event["type"] == "start_kyoku":
            writer = _HandWriter(event, first, rules)
        elif event["type"] == "end_kyoku":
            yield writer
            writer = None
        else:
            writer.write(event)


def recorded_tenhou6_log(events: list[dict], *, results: list[list]) -> dict:
    """Reassemble a recorded game in its original log seats with its stated results.

    The reader can recover the play without fully interpreting the settlement.
    Even a hand with no stated result has its own slot in ``results``.
    """
    start = events[0]
    rules = TABLES[start["num_players"]]
    log = [hand.entry(result) for hand, result in zip(_written_hands(events, 0, rules), results, strict = True)]
    return dict(name = list(start["names"]) + [""] * (SLOTS - rules.players), rule = start["rule"], log = log)


def tenhou6_log(events: list[dict], *, names: list[str], east: bool) -> dict:
    """A complete game's MJAI events (``live_table.MahjongLiveTable``'s) as a tenhou.net/6 log.

    Seat 0 of the log is the first dealer, as Tenhou seats a game: table
    seat ``s`` is log seat ``(s - first dealer) % players``, and ``names`` (by table
    seat) follow their seats. Each hand's result entry is ``hand_results``'s,
    in the log's seats. ``read_tenhou6`` reads the log back to the same events
    in the log's seats, apart from what a log does not record (see the
    module README).
    """

    results = hand_results(events)
    if not events or events[0]["type"] != "start_game" or events[-1]["type"] != "end_game":
        raise ValueError("A game's events run from start_game to end_game.")
    starts = [event for event in events if event["type"] == "start_kyoku"]
    if not starts:
        raise ValueError("A game plays at least one hand.")
    rules = TABLES[len(starts[0]["scores"])]
    if len(names) != rules.players:
        raise ValueError("A game names each player.")
    # Its first dealer, who sits at seat 0 of the log: the first hand's dealer less the hands dealt before it in the
    # rotation. A game that opens past East 1 (a single hand taken from a game) has one as well.
    first = (starts[0]["oya"] - (starts[0]["kyoku"] - 1)) % rules.players
    if len(results) != len(starts):
        raise ValueError(f"{len(starts)} hands start, {len(results)} end.")
    log = [hand.entry(hand.seated_result(result))
           for hand, result in zip(_written_hands(events, first, rules), results, strict = True)]
    labels = [str(names[(first + seat) % rules.players]) for seat in rules.seats]
    return dict(name = labels + [""] * (SLOTS - rules.players), rule = rules.record_rule(east = east), log = log)


def _format_note(kind: str, hand_index: int | None, sentence: str, **fields) -> dict:
    return dict(kind = kind, hand_index = hand_index, sentence = sentence, **fields)


def _format_log(log: dict) -> tuple[dict, list[dict], TableRules]:
    """Normalize only representation; retain results and each hand's incoming ledger."""
    if not isinstance(log, dict) or not isinstance(log.get("log"), list) or not log["log"]:
        raise TenhouLogError("A tenhou.net/6 log is an object with a non-empty 'log' list.")
    if log.get("rule") is not None and not isinstance(log["rule"], dict):
        raise TenhouLogError("The explicit rule must be an object.")
    canonical = copy.deepcopy(log)
    rule = canonical.get("rule") or {}
    disp = rule.get("disp", "")
    if not isinstance(disp, str):
        raise TenhouLogError("The explicit rule display must be a string.")
    rules = tenhou_table(canonical)
    if rules is None:
        if "三" in disp and any(tenhou_deal(entry) == YONMA for entry in canonical["log"]):
            raise UnsupportedTenhouLog("The rule names a three-player game, but four seats are dealt.")
        raise TenhouLogError("The recorded deals do not establish the table variant.")
    notes = []
    names = canonical.get("name")
    if not isinstance(names, list) or len(names) not in (rules.players, SLOTS):
        canonical["name"] = [f"Seat {seat}" for seat in rules.seats]
        notes.append(_format_note("names_missing", None, "Missing player labels use the seat positions."))
    if not disp:
        rounds = [entry[0][0] for entry in canonical["log"] if isinstance(entry, list) and entry
                  and isinstance(entry[0], list) and entry[0] and type(entry[0][0]) is int]
        rule["disp"] = rules.display_prefix + ("南" if any(round_ >= SLOTS for round_ in rounds) else "東")
        notes.append(_format_note("rule_inferred", None, "Missing game length uses the recorded round numbers."))
    elif ("東" in disp) == ("南" in disp):
        raise UnsupportedTenhouLog("The explicit rule names neither an East-only nor a South game.")
    red_fields = ("aka", "aka51", "aka52", "aka53")
    if not any(key in rule for key in red_fields):
        if disp and "赤" not in disp:
            raise UnsupportedTenhouLog("Only games with red fives can be reviewed.")
        observed = [code for entry in canonical["log"] if isinstance(entry, list) and len(entry) >= 4 + 3 * rules.players
                    for field in entry[2:4 + 3 * rules.players] if isinstance(field, list) for code in field if type(code) is int]
        if not any(code in (51, 52, 53) for code in observed):
            raise UnsupportedTenhouLog("The record does not establish a game with red fives.")
        rule["aka"] = 1
        notes.append(_format_note("rule_inferred", None, "Recorded red fives establish the missing red-five rule."))
    if not any(rule.get(key) for key in red_fields):
        raise UnsupportedTenhouLog("Only games with red fives can be reviewed.")
    canonical["rule"] = rule
    for index, entry in enumerate(canonical["log"]):
        fields = 4 + 3 * rules.players
        if not isinstance(entry, list) or len(entry) not in (fields, fields + 1, 16, 17):
            continue
        if len(entry) in (fields, 16):
            entry.append(None)
        dealer = dealer_draw(entry, rules)
        if dealer is not None:
            notes.append(_format_note("deal_14", index, "The recorded dealer tile fourteen is the first draw.",
                                      seat = dealer, event_index = 1))
    return canonical, notes, rules


def _validate_physical_tiles(hand: _Hand, rule: dict) -> None:
    counts = Counter(code for held in hand.dealt for code in held)
    for event in hand.events:
        if event["type"] == "tsumo":
            counts[_CODES[event["pai"]]] += 1
        elif event["type"] == "dora" and event["dora_marker"] != "?":
            counts[_CODES[event["dora_marker"]]] += 1
    if hand.doras:
        counts[hand.doras[0]] += 1
    for code, count in counts.items():
        suit = code - 50 if code >= 51 else code // 10
        red = bool(rule.get("aka", 0) or rule.get(f"aka{50 + suit}", 0))
        limit = (1 if red else 0) if code >= 51 else (3 if red else 4) if code in (15, 25, 35) else 4
        if tile_type(tile_id(name_for(code))) not in hand.rules.tile_types or count > limit:
            raise TenhouLogError(f"Too many physical copies of {name_for(code)}.")


def _view_key(value):
    """Exact authoritative seat registers, excluding the model's temporal cache."""
    from dataclasses import fields, is_dataclass
    import numpy as np

    if is_dataclass(value):
        return tuple((field.name, _view_key(getattr(value, field.name))) for field in fields(value))
    if isinstance(value, tuple):
        return tuple(_view_key(item) for item in value)
    if hasattr(value, "shape"):
        array = np.asarray(value)
        return array.shape, array.dtype.str, array.tobytes()
    return value


def _convergence(first: list[dict], others: list[list[dict]], *, east: bool) -> tuple[int, int] | None:
    """The common boundary where all four authoritative seat views agree."""
    from .host.table import MahjongHostTable
    from .mjai_tracker import Tracker

    readings = [first, *others]
    if any(len(events) != len(first) for events in readings):
        return None
    beginning = next((at for at in range(len(first)) if any(events[at] != first[at] for events in others)), len(first))
    if beginning == len(first):
        return beginning, beginning
    last_difference = max(at for at in range(beginning, len(first)) if any(events[at] != first[at] for events in others))
    trackers = [[Tracker(MahjongHostTable(version = "host", east = east), seat) for seat in YONMA.seats]
                for _ in readings]
    for at in range(len(first)):
        for stream, seats in zip(readings, trackers, strict = True):
            for tracker in seats:
                tracker.feed(stream[at])
                tracker.drain()
        if at < last_difference:
            continue
        views = []
        for seats in trackers:
            positions = [tracker.information_set() for tracker in seats]
            if any(position is None or tracker.problem is not None for position, tracker in zip(positions, seats, strict = True)):
                break
            # These summaries encode the global order being disambiguated;
            # the accepted first reading supplies that temporal context.
            views.append(tuple((tuple((name, _view_key(getattr(position.state, name)))
                                      for name in position.state._fields if name not in ("tracker", "host_tracker")),
                                _view_key(position.state.tracker.kan_hand_red), position.dora_markers)
                               for position in positions))
        if len(views) == len(readings) and all(view == views[0] for view in views[1:]):
            return beginning, at + 1
    return None


class _LogReader:
    """One physical grammar and deterministic call-order search for every intake path."""

    def __init__(self, log: dict):
        self.source = copy.deepcopy(log)
        self.log, self.notes, self.rules = _format_log(log)
        self.rule = self.log["rule"]

    def _read_hand(self, entry: list) -> tuple[_Hand, list[dict], tuple[int, int] | None]:
        accepted, failures, seen = [], [], set()
        attempts = 0

        def read(picks):
            nonlocal attempts
            attempts += 1
            if attempts > _MAX_HAND_READINGS:
                raise TenhouLogError(f"Call-order search exceeds {_MAX_HAND_READINGS} readings for this hand.")
            hand = _Hand(entry, picks, self.rule, self.rules)
            try:
                hand.play()
                evidence = repr(hand.events)
                if evidence not in seen:
                    hand.stated()
                    _validate_physical_tiles(hand, self.rule)
                    seen.add(evidence)
                    accepted.append(hand)
            except TenhouLogError as error:
                failures.append(error)
            for depth in range(len(hand.choices) - 1, len(picks) - 1, -1):
                for other in range(hand.choices[depth][0] + 1, hand.choices[depth][1]):
                    read((*(choice for choice, _ in hand.choices[:depth]), other))

        read(())
        if not accepted:
            raise failures[0] if failures else TenhouLogError("No complete physical reading.")
        first = accepted[0]
        ambiguity = None
        if len(accepted) > 1:
            # The host can only prove convergence of four-seat views.
            if self.rules == YONMA:
                ambiguity = _convergence(first.events, [hand.events for hand in accepted[1:]], east = "東" in self.rule["disp"])
            if ambiguity is None:
                raise TenhouLogError("Complete call-order readings do not rebuild the same seat views.")
        return first, first.events, ambiguity

    def read(self) -> TenhouGame:
        names = tuple(str(name) for name in self.log["name"][:self.rules.players])
        events = [dict(type = "start_game", names = list(names), aka_flag = True, num_players = self.rules.players,
                       rule = copy.deepcopy(self.rule))]
        issues, rebuilt, previous, last = [], 0, None, None
        for index, entry in enumerate(self.log["log"]):
            offset = len(events)
            try:
                entry = playing_fields(entry, self.rules)
                hand, played, ambiguity = self._read_hand(entry)
            except TenhouLogError as error:
                issues.append(UnjudgedSpan(offset, offset, "hand_not_rebuilt", str(error), index))
                last = None
                continue
            if previous is not None and (entry[1], entry[0][2]) != previous:
                self.notes.append(_format_note("opening_disagreement", index,
                    "This hand keeps its own recorded opening, despite the preceding settlement."))
            events += played
            if ambiguity is not None:
                start, stop = ambiguity
                issues.append(UnjudgedSpan(offset + start, offset + stop, "ambiguous_record",
                                           "Convergent readings use the first call-priority/seat reading.", index))
            unknown = next((at for at, event in enumerate(played)
                            if event.get("dora_marker") == "?"), None)
            if unknown is not None:
                issues.append(UnjudgedSpan(offset + unknown, len(events), "missing_information",
                                           "A turned indicator is not named by the record.", index))
            if hand.result_missing:
                terminal = next((at for at, event in enumerate(played) if event["type"] in ("hora", "ryukyoku")), len(played) - 1)
                reason = "hand_not_rebuilt" if hand.ending_unreadable else "missing_information"
                issues.append(UnjudgedSpan(offset + terminal, len(events), reason,
                                           "The result metadata is missing or unreadable; no result was inferred.", index))
            rebuilt += 1
            previous, last = (hand.scores, hand.kyotaku), hand
        if not rebuilt:
            detail = issues[0].message if issues else "No recorded hand can be rebuilt."
            raise TenhouLogError(detail)
        end = dict(type = "end_game")
        if last is not None and last.scores is not None:
            end["scores"] = final_scores(last.scores, last.kyotaku)
        events.append(end)
        return TenhouGame(names, "東" in self.rule["disp"], True, events, copy.deepcopy(self.rule),
                          self.source, tuple(issues), tuple(self.notes))


def read_tenhou6(log: dict) -> TenhouGame:
    """Read the log's facts; an unrebuilt hand does not discard other readable hands."""
    return _LogReader(log).read()


def normalize_tenhou6(log: dict) -> tuple[dict, list[dict]]:
    """Fact-preserving format normalization through the same physical log reader."""
    reader = _LogReader(log)
    reader.read()
    return reader.log, reader.notes
