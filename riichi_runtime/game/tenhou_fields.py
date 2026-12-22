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
"""Tenhou wire fields shared by record intake and the physical reader."""

from __future__ import annotations

import re

from .table_rules import TableRules

# Tenhou numbers winds and meld directions on four wire slots even with North vacant.
SLOTS = 4
TSUMOGIRI = 60
# A daiminkan's discard slot: it discards after its replacement draw. Tenhou leaves it out when that draw wins (a
# rinshan tsumo): the hand ends with no discard to stand for.
KAN_PLACEHOLDER = 0
WIN = "和了"
NAMES = {**{10 * suit + number: f"{number}{'mps'[suit - 1]}" for suit in (1, 2, 3) for number in range(1, 10)},
          **{40 + index: name for index, name in enumerate("ESWNPFC", 1)},
          51: "5mr", 52: "5pr", 53: "5sr"}
DRAWS = {"流局": "exhaustive", "全員聴牌": "exhaustive", "全員不聴": "exhaustive", "流し満貫": "nagashi",
          "九種九牌": "kyuushu", "四風連打": "four_winds", "四家立直": "four_riichis", "三家和了": "three_rons",
          "四槓散了": "four_kans", "四開槓": "four_kans"}
# A win's stated point line: its value (fu and han, han alone, or a limit's name, 切り上げ満貫 being the mangan some
# clients round 30 fu 4 han and 60 fu 3 han up to), then the payment, one figure or the two a non-dealer's tsumo pays
# (`a-b`, or `a/b` in Tenhou's English client), then Tenhou's 点, 点∀ where every other seat pays the figure, or the English
# client's ` ALL`; the English client omits 点. A line may also state the payment alone, with its 点, as converted logs
# do. Result annotations can contain the point line and a separate han total.
_PAYMENT = r"(?P<first>[0-9]+)(?:[-/](?P<second>[0-9]+))?"
_VALUED_LINE = re.compile(
    r"(?:(?:(?P<fu>[0-9]+)符)?(?P<han>[0-9]+)[飜翻]"
    r"|(?P<limit>満貫|跳満|倍満|三倍満|数え役満|切り上げ満貫|役満|ダブル役満|トリプル役満|[0-9]+倍役満))"
    rf"{_PAYMENT}(?P<mark>点∀?| ALL)?")
_PAYMENT_LINE = re.compile(rf"{_PAYMENT}(?P<mark>点∀?)")
_HAN_TOTAL = re.compile(r"[0-9]+[飜翻]")


def point_line(text: str) -> dict | None:
    """A win's stated point line read into its parts, or None for text it cannot read: such a line stays the record's
    text, unread, and refuses nothing.

    ``fu`` and ``han`` are the stated numbers (``fu`` None where the line states han alone; both None for a limit or a
    bare payment), ``limit`` the stated limit's name, ``payment`` the figure each payer pays, or the two a non-dealer's
    tsumo takes, lowest first, and ``all`` whether every other seat pays the one figure. Statements from the record,
    never a re-scoring of the hand.
    """

    valued = _VALUED_LINE.fullmatch(text)
    line = valued if valued is not None else _PAYMENT_LINE.fullmatch(text)
    if line is None:
        return None
    figures = [int(line["first"])] if line["second"] is None else sorted((int(line["first"]), int(line["second"])))
    value = dict(fu = None, han = None, limit = None) if valued is None else dict(
        fu = None if valued["fu"] is None else int(valued["fu"]), han = None if valued["han"] is None else int(valued["han"]),
        limit = valued["limit"])
    return dict(value, payment = figures, all = line["mark"] in ("点∀", " ALL"))


class TenhouLogError(ValueError):
    """The log is not a tenhou.net/6 game this reader can replay."""


class UnsupportedTenhouLog(TenhouLogError):
    """A supported log format describing a game outside supported Riichi rules."""


def validate_play(entry: object, rules: TableRules) -> None:
    """Validate foreign field shapes before either interpretation uses them."""

    if not isinstance(entry, list) or len(entry) != 5 + 3 * rules.players:
        raise TenhouLogError("Invalid hand field count.")
    if not isinstance(entry[0], list) or len(entry[0]) != 3 or type(entry[0][0]) is not int:
        raise TenhouLogError("A hand needs its round and dealer.")
    if any(not isinstance(entry[index], list) for index in range(1, len(entry) - 1) if index != 3):
        raise TenhouLogError("Scores, indicators, deals, draws and discards must be lists.")
    for index in (2, *range(4, len(entry) - 1, 3)):
        names_for(entry[index])
    for seat in rules.seats:
        for move in [*entry[5 + 3 * seat], *entry[6 + 3 * seat]]:
            if type(move) is int:
                if move not in (TSUMOGIRI, KAN_PLACEHOLDER):
                    name_for(move)
            elif isinstance(move, str):
                letter, _, tiles = meld(move)
                if letter == "r" and tiles == [TSUMOGIRI]:
                    continue
                names_for(tiles)
            else:
                raise TenhouLogError(f"Not a recorded draw or action: {move!r}.")
    (round_, honba, kyotaku), scores = entry[:2]
    if (any(type(counter) is not int for counter in (round_, honba, kyotaku))
            or any(type(score) is not int for score in scores)):
        raise TenhouLogError("Round counters and opening scores must be integers.")
    if not 0 <= round_ < 16 or round_ % SLOTS not in rules.seats or len(scores) != rules.players:
        raise TenhouLogError("Invalid round or scores.")
    for seat in rules.seats:
        hand = entry[4 + 3 * seat]
        if len(hand) != 13:
            raise TenhouLogError(f"Seat {seat} is dealt {len(hand)} tiles.")


def win_details(details: list) -> dict:
    """A Tenhou win's stated details, shared by the reader and stored-review migration.

    ``yaku`` is an ordered list of ``[name, han]`` (``None`` for yakuman),
    ``points`` is the exact fu/han or limit and payment text, kept as the
    record states it whether or not ``point_line`` can read it, and ``pao`` is
    the liable seat or ``None`` when the entry names the winner itself. These
    are statements from the record, never a re-scoring of the hand.
    """

    if (len(details) < 4 or type(details[2]) is not int or not 0 <= details[2] < SLOTS
            or not isinstance(details[3], str)):
        raise TenhouLogError("A win needs a liability seat and point text.")
    yaku, points = [], details[3]
    for text in details[4:]:
        if not isinstance(text, str):
            raise TenhouLogError(f"Not a stated yaku: {text!r}.")
        if point_line(text) is not None:
            if points:
                raise TenhouLogError("A win states more than one point line.")
            points = text
            continue
        if _HAN_TOTAL.fullmatch(text):
            continue
        if not text.endswith(")"):
            raise TenhouLogError(f"Not a stated yaku: {text!r}.")
        name, separator, value = text[:-1].rpartition("(")
        if not name or not separator or (value != "役満" and not (value.endswith(("飜", "翻")) and value[:-1].isdecimal())):
            raise TenhouLogError(f"Not a stated yaku: {text!r}.")
        yaku.append([name, None if value == "役満" else int(value[:-1])])
    if not points:
        raise TenhouLogError("A win needs stated point text.")
    return dict(yaku = yaku, points = points, pao = None if details[2] == details[0] else details[2])


def name_for(code: object) -> str:
    if type(code) is not int or code not in NAMES:
        raise TenhouLogError(f"Not a tile: {code!r}.")
    return NAMES[code]


def names_for(codes) -> list[str]:
    return [name_for(code) for code in codes]


def meld(text: str) -> tuple[str, int, list[int]]:
    """A call, kan or riichi string: its letter, how many tiles precede the letter, and the tiles, the marked one first."""

    letters = [index for index, char in enumerate(text) if char.isalpha()]
    if len(letters) != 1 or letters[0] % 2:
        raise TenhouLogError(f"Not a meld: {text!r}.")
    at = letters[0]
    digits = text[:at] + text[at + 1:]
    if not digits.isascii() or not digits.isdigit() or len(digits) % 2:
        raise TenhouLogError(f"Not a meld: {text!r}.")
    tiles = [int(digits[index:index + 2]) for index in range(0, len(digits), 2)]
    position = at // 2
    if position >= len(tiles):
        raise TenhouLogError(f"Not a meld: {text!r}.")
    return text[at], position, [tiles.pop(position)] + tiles


def playing_fields(entry: list, rules: TableRules) -> list:
    """Remove the wire padding from a hand without changing the source log."""
    if not isinstance(entry, list) or len(entry) not in (5 + 3 * rules.players, 17):
        raise TenhouLogError("Invalid hand field count.")
    body = entry[:-1]
    if body[13:] == [[], [], []] and rules.players < SLOTS:
        body = body[:13]

    def ledger(values):
        if isinstance(values, list) and len(values) == SLOTS and not any(values[rules.players:]):
            return values[:rules.players]
        return values

    body[1] = ledger(body[1])
    result = entry[-1]
    if isinstance(result, list) and result:
        result = result.copy()
        for index in range(1, len(result), 2):
            result[index] = ledger(result[index])
    return [*body, result]


def dealer_draw(entry: list, rules: TableRules) -> int | None:
    """Move a fourteenth dealer tile into the draw column of a private copy."""
    counters = entry[0]
    if not isinstance(counters, list) or len(counters) != 3 or type(counters[0]) is not int or not 0 <= counters[0] < 16:
        return None
    dealer = counters[0] % SLOTS
    if dealer not in rules.seats:
        return None
    index = 4 + 3 * dealer
    hand, takes = entry[index:index + 2]
    if not isinstance(hand, list) or len(hand) != 14 or not isinstance(takes, list):
        return None
    entry[index:index + 2] = [hand[:-1], [hand[-1], *takes]]
    return dealer


def payments(values: object, rules: TableRules) -> list[int] | None:
    if isinstance(values, list) and len(values) == rules.players and all(type(value) is int for value in values):
        return values
    return None


def winners_for(result: object, rules: TableRules) -> list[tuple[int, int, list[int] | None]] | None:
    """An empty list for a draw and None for a malformed win."""
    if not isinstance(result, list) or not result or result[0] != WIN:
        return []
    if len(result) < 3 or len(result) % 2 == 0:
        return None
    winners = []
    for deltas, details in zip(result[1::2], result[2::2]):
        if (not isinstance(details, list) or len(details) < 2
                or any(type(seat) is not int or not 0 <= seat < rules.players for seat in details[:2])):
            return None
        winners.append((details[0], details[1], payments(deltas, rules)))
    return winners


def draw_payments(result: list, reason: str, rules: TableRules) -> list[int] | None:
    delta = result[1] if len(result) > 1 else None
    if len(result) == 1 and (result[0] in ("全員聴牌", "全員不聴") or reason in (
            "four_winds", "four_kans", "four_riichis", "three_rons", "kyuushu")):
        # These result heads state both zero payment and which hands are shown.
        delta = [0] * rules.players
    return payments(delta, rules)
