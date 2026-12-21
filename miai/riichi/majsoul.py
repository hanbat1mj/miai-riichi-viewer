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
"""Mahjong Soul games, read with an account of the server's own.

A shared link names a game and carries nothing of it: the game's server gives the record to a signed-in player only. The
account file holds the sign-in token, never a password, and is written by ``python -m miai.riichi.majsoul FILE``, which
its owner runs. Reads are few and spaced out, over one connection opened for them and closed after.

The conversion to tenhou.net/6 follows tensoul (https://github.com/Equim-chan/tensoul, MIT) and
tensoul-py-ng (https://github.com/unStatiK/tensoul-py-ng, MIT); see LICENSES.md.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from miai.server.errors import PlayerError

log = logging.getLogger("miai.riichi.majsoul")

SITE = "https://mahjongsoul.game.yo-star.com"
PASSPORT = "https://passport.mahjongsoul.com"
YOSTAR = 7  # the kind of sign-in a Yostar account makes
AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
TIMEOUT = 15
READS_A_DAY = 100
SPACING = 5  # seconds between two reads

HOSTS = ("mahjongsoul.game.yo-star.com", "game.mahjongsoul.com", "game.maj-soul.com", "game.maj-soul.net")
GAME = re.compile(r"([0-9a-z]{6}-[0-9a-z]{8}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{12})(?:_a?(\d+))?(?:_(\d))?")


# --- The link ---------------------------------------------------------------------------------------------------------

@dataclass(frozen = True)
class Link:
    game: str
    account: int | None  # whose view was shared


def _plain(game: str) -> str:
    """The id an anonymous link hides: each letter and digit moved on by its place."""
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    return "".join(c if c == "-" else digits[(digits.index(c) + 55 - i) % 36] for i, c in enumerate(game))


def parse_link(link: str) -> Link | None:
    """The game a Mahjong Soul link names, or None for another site's link."""
    parts = urllib.parse.urlsplit(link)
    if (parts.hostname or "").removeprefix("www.") not in HOSTS:
        return None
    found = GAME.fullmatch(urllib.parse.parse_qs(parts.query).get("paipu", [""])[0].strip())
    if found is None:
        raise PlayerError("link_unrecognized", "That Mahjong Soul link names no game.")
    game, account, hidden = found.groups()
    seen = None if account is None else (((int(account) - 1358437) ^ 86216345) - 1117113) // 7
    return Link(_plain(game) if hidden == "2" else game, seen)


# --- The messages -----------------------------------------------------------------------------------------------------

def _varint(value: int) -> bytes:
    value &= (1 << 64) - 1
    out = bytearray()
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def _read_varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        value |= (byte & 127) << shift
        at, shift = at + 1, shift + 7
        if byte < 128:
            return value, at


class Protocol:
    """Protocol buffers as the game's own published definition (liqi.json) describes them, to and from dicts. A field
    left out reads as its empty value; one the definition does not name is skipped."""

    EMPTY = {"string": "", "bytes": b"", "bool": False}
    WHOLE = ("uint32", "int32", "uint64", "int64", "bool")

    def __init__(self, definition: dict) -> None:
        self.types = definition["nested"]["lq"]["nested"]

    def _type(self, name: str, inside: str) -> dict:
        return self.types[inside].get("nested", {}).get(name) or self.types[name]

    def encode(self, name: str, values: dict) -> bytes:
        out = b""
        for key, value in values.items():
            field = self.types[name]["fields"][key]
            for item in value if field.get("rule") == "repeated" else [value]:
                kind, tag = field["type"], field["id"] << 3
                if kind in self.WHOLE:
                    out += _varint(tag) + _varint(int(item))
                else:
                    data = item.encode() if kind == "string" else item if kind == "bytes" else self.encode(kind, item)
                    out += _varint(tag | 2) + _varint(len(data)) + data
        return out

    def decode(self, name: str, data: bytes) -> dict:
        return self._decode(self.types[name], name, data)

    def _decode(self, shape: dict, name: str, data: bytes) -> dict:
        if "values" in shape:
            raise ValueError(f"{name} is an enum")
        fields = {field["id"]: (key, field) for key, field in shape["fields"].items()}
        out = {key: [] if field.get("rule") == "repeated" else self.EMPTY.get(field["type"], 0 if field["type"] in
               (*self.WHOLE, "float", "double") else None) for key, field in shape["fields"].items()}
        at = 0
        while at < len(data):
            tag, at = _read_varint(data, at)
            wire = tag & 7
            if wire == 0:
                raw, at = _read_varint(data, at)
            elif wire == 2:
                size, at = _read_varint(data, at)
                raw, at = data[at:at + size], at + size
                if len(raw) != size:
                    raise ValueError("A message is cut short.")
            elif wire in (1, 5):
                size = 8 if wire == 1 else 4
                raw, at = data[at:at + size], at + size
            else:
                raise ValueError(f"Wire type {wire}")
            if tag >> 3 not in fields:
                continue
            key, field = fields[tag >> 3]
            kind = field["type"]
            if wire == 2 and (kind in self.WHOLE):  # numbers packed together
                items, place = [], 0
                while place < len(raw):
                    item, place = _read_varint(raw, place)
                    items.append(self._value(kind, item, name))
            else:
                items = [self._value(kind, raw, name)]
            if field.get("rule") == "repeated":
                out[key] += items
            else:
                out[key] = items[-1]
        return out

    def _value(self, kind: str, raw, name: str):
        if kind == "bool":
            return bool(raw)
        if kind in ("int32", "int64"):
            return raw - (1 << 64) if raw >> 63 else raw
        if kind in self.WHOLE or kind == "bytes":
            return raw
        if kind == "string":
            return raw.decode("utf-8", "replace")
        if kind in ("float", "double"):
            return struct.unpack("<f" if kind == "float" else "<d", raw)[0]
        shape = self._type(kind, name)
        return raw if "values" in shape else self._decode(shape, kind if kind in self.types else name, raw)

    def unwrap(self, data: bytes) -> tuple[str, dict]:
        """A message that carries its own name."""
        wrapper = self.decode("Wrapper", data)
        name = wrapper["name"].removeprefix(".lq.")
        return name, self.decode(name, wrapper["data"])


# --- The record as a tenhou.net/6 log -----------------------------------------------------------------------------------

YAKU = {1: "門前清自摸和", 2: "立直", 3: "槍槓", 4: "嶺上開花", 5: "海底摸月", 6: "河底撈魚", 7: "役牌 白", 8: "役牌 發",
        9: "役牌 中", 12: "断幺九", 13: "一盃口", 14: "平和", 15: "混全帯幺九", 16: "一気通貫", 17: "三色同順", 18: "両立直",
        19: "三色同刻", 20: "三槓子", 21: "対々和", 22: "三暗刻", 23: "小三元", 24: "混老頭", 25: "七対子", 26: "純全帯幺九",
        27: "混一色", 28: "二盃口", 29: "清一色", 30: "一発", 31: "ドラ", 32: "赤ドラ", 33: "裏ドラ", 34: "抜きドラ", 35: "天和",
        36: "地和", 37: "大三元", 38: "四暗刻", 39: "字一色", 40: "緑一色", 41: "清老頭", 42: "国士無双", 43: "小四喜", 44: "四槓子",
        45: "九蓮宝燈", 46: "八連荘", 47: "純正九蓮宝燈", 48: "四暗刻単騎", 49: "国士無双１３面", 50: "大四喜", 59: "人和"}
DRAWN = 60  # tenhou.net/6 for a tile thrown as it was drawn
# The rules of the event modes, none of which Miai plays.
OTHER_GAMES = ("guyi_mode", "dora3_mode", "begin_open_mode", "jiuchao_mode", "muyu_mode", "open_hand", "xuezhandaodi",
               "huansanzhang", "chuanma", "reveal_discard", "field_spell_mode", "zhanxing", "tianming_mode", "yongchang_mode",
               "hunzhiyiji_mode", "wanxiangxiuluo_mode", "beishuizhizhan_mode")


def _tile(name: str) -> int:
    number, suit = int(name[0]), "mpsz".index(name[1]) + 1
    return 50 + suit if number == 0 else 10 * suit + number


def _plain_tile(tile: int) -> int:
    return (tile - 50) * 10 + 5 if tile > 50 else tile


class _Hand:
    """One hand as its records come."""

    def __init__(self, start: dict) -> None:
        self.players = len(start["scores"])
        self.dealer = start["ju"]
        self.round = [4 * start["chang"] + start["ju"], start["ben"], start["liqibang"]]
        self.scores = (start["scores"] + [0])[:4]
        self.doras = [_tile(t) for t in start["doras"] or [start["dora"]]]
        self.hands = [[_tile(t) for t in start[f"tiles{seat}"]] for seat in range(4)]
        self.takes: list[list] = [[], [], [], []]
        self.throws: list[list] = [[], [], [], []]
        self.first = self.hands[self.dealer].pop()
        self.takes[self.dealer].append(self.first)
        self.last = self.dealer  # who gave the last tile
        self.riichis = self.kans = 0
        self.ura: list[int] = []

    def feed(self, name: str, e: dict) -> list | None:
        """The hand's result when this record ends it."""
        if len(e.get("doras") or []) > len(self.doras):
            self.doras = [_tile(t) for t in e["doras"]]
        if name == "RecordDealTile":
            self.takes[e["seat"]].append(_tile(e["tile"]))
        elif name == "RecordDiscardTile":
            seat, tile = e["seat"], _tile(e["tile"])
            drawn = e["moqie"] or seat == self.dealer and not self.throws[seat] and tile == self.first
            riichi = e["is_liqi"] or e["is_wliqi"]
            self.riichis += riichi
            self.throws[seat].append(f"r{DRAWN if drawn else tile}" if riichi else DRAWN if drawn else tile)
            self.last = seat
        elif name == "RecordChiPengGang":
            self.call(e)
        elif name == "RecordAnGangAddGang":
            self.own_kan(e)
        elif name == "RecordBaBei":
            self.throws[e["seat"]].append("f44")
            self.last = e["seat"]
        elif name == "RecordHule":
            return self.won(e)
        elif name == "RecordNoTile":
            return self.ran_out(e)
        elif name == "RecordLiuJu":
            return [{1: "九種九牌", 2: "四風連打", 3: "四槓散了", 4: "四家立直", 5: "三家和了"}.get(
                e["type"], "四家立直" if self.riichis == 4 else "流局")]
        return None

    def call(self, e: dict) -> None:
        *own, taken = [_tile(t) for t in e["tiles"]]
        seat = e["seat"]
        if e["type"] == 0:
            self.takes[seat].append(f"c{taken}{own[0]}{own[1]}")
            return
        kan = e["type"] == 2
        place = (seat - self.last + 3) % 4  # the called tile stands where its giver sits
        parts = [str(t) for t in own]
        parts.insert(3 if kan and place == 2 else place, f"{'m' if kan else 'p'}{taken}")
        self.takes[seat].append("".join(parts))
        if kan:
            self.throws[seat].append(0)
            self.kans += 1

    def own_kan(self, e: dict) -> None:
        seat, tile = e["seat"], _tile(e["tiles"])
        plain = _plain_tile(tile)
        self.last = seat
        self.kans += 1
        if e["type"] == 3:
            red = 50 + plain // 10 if plain < 40 and plain % 10 == 5 else plain
            self.throws[seat].append(f"{red}{plain}{plain}a{plain}")
            return
        for taken in self.takes[seat]:
            if isinstance(taken, str) and "p" in taken:
                tiles = [int(t) for t in re.findall(r"\d\d", taken)]
                if _plain_tile(tiles[0]) == plain:
                    # The added tile goes in before the one it is laid on.
                    self.throws[seat].append(taken.replace("p", f"k{tile}"))
                    return
        raise ValueError("A tile was added to no pon.")

    def ran_out(self, e: dict) -> list:
        given = [s["delta_scores"] for s in e["scores"] if s["delta_scores"]]
        delta = [sum(d[seat] for d in given) if seat < self.players else 0 for seat in range(4)]
        if e["liujumanguan"]:
            return ["流し満貫", delta]
        if given:
            return ["流局", delta]
        ready = [p["tingpai"] for p in e["players"]]
        return ["全員聴牌" if ready and all(ready) else "全員不聴", delta]

    def won(self, e: dict) -> list:
        wins = e["hules"]
        total = (e["delta_scores"] + [0])[:4]
        shares = []
        for win in wins[1:]:  # the first winner takes the sticks and the counters, and whatever else was paid
            share = [0] * 4
            share[win["seat"]], share[self.last] = win["point_rong"], -win["point_rong"]
            shares.append(share)
        shares.insert(0, [t - sum(s[seat] for s in shares) for seat, t in enumerate(total)])
        result: list = ["和了"]
        for win, share in zip(wins, shares, strict = True):
            self.ura = max(self.ura, [_tile(t) for t in win["li_doras"]], key = len)
            giver = win["seat"] if win["zimo"] else self.last
            result += [share, [win["seat"], giver, win["seat"], self.worth(win), *self.yaku(win)]]
        return result

    def worth(self, win: dict) -> str:
        dealer, each, most = win["qinjia"], win["point_zimo_xian"], win["point_zimo_qin"]
        points = f"{win['point_rong']}点" if not win["zimo"] else f"{each}点∀" if dealer else f"{each}-{most}点"
        whole = (each * 2 if dealer else each * 2 + most) if win["zimo"] else win["point_rong"] * 2 // 3 if dealer else win["point_rong"]
        for least, name in ((32000, "役満"), (24000, "三倍満"), (16000, "倍満"), (12000, "跳満"), (8000, "満貫")):
            if whole >= least:
                return ("数え役満" if name == "役満" and not win["yiman"] else name) + points
        return f"{win['fu']}符{win['count']}飜{points}"

    def yaku(self, win: dict) -> list[str]:
        out = []
        for fan in win["fans"]:
            if fan["id"] == 10:
                name = "自風 " + "東南西北"[(win["seat"] - self.dealer) % self.players]
            elif fan["id"] == 11:
                name = "場風 " + "東南西北"[self.round[0] // 4]
            else:
                name = YAKU.get(fan["id"])
                if name is None:
                    raise PlayerError("log_unsupported", "The game has hands Miai does not know.")
            out.append(f"{name}(役満)" if win["yiman"] else f"{name}({fan['val']}飜)")
        return out

    def written(self, result: list) -> list:
        seats = [part for seat in range(self.players) for part in (self.hands[seat], self.takes[seat], self.throws[seat])]
        # tenhou.net/6 leaves a sanma table's fourth seat in, empty.
        return [self.round, self.scores, self.doras, self.ura, *seats, *([[], [], []] if self.players == 3 else []), result]


def convert(protocol: Protocol, answer: dict, account: int | None) -> tuple[dict, int | None]:
    """A fetched record as a tenhou.net/6 log, and the seat of the account whose link it was."""
    head = answer["head"]
    mode = head["config"]["mode"] or {}
    detail, meta = mode.get("detail_rule") or {}, head["config"]["meta"] or {}
    players = len(head["result"]["players"])
    if players not in (3, 4) or any(detail.get(key) for key in OTHER_GAMES) or mode.get("mode", 0) % 10 not in (1, 2):
        raise PlayerError("log_unsupported", "Miai reads four and three player games with the common rules.")
    details = protocol.unwrap(answer["data"])[1]
    records = details["records"] or [a["result"] for a in details["actions"] if a["result"]]
    hands, hand = [], None
    for record in records:
        name, body = protocol.unwrap(record)
        if name == "RecordNewRound":
            hand = _Hand(body)
        elif hand is not None:
            result = hand.feed(name, body)
            if result is not None:
                hands.append(hand.written(result))
                hand = None
    if not hands:
        raise PlayerError("log_unsupported", "The game has no finished hand.")
    reds = players - 1 if meta.get("mode_id") else detail.get("dora_count", 0)
    names = ["AI"] * players
    for player in head["accounts"]:
        names[player["seat"]] = player["nickname"]
    title = f"雀魂{'三' if players == 3 else ''}{'東' if mode['mode'] % 10 == 1 else '南'}喰{'赤' if reds else ''}"
    rule = dict(disp = title, aka51 = int(reds > 0 and players == 4), aka52 = 2 if reds == 4 else int(reds > 0), aka53 = int(reds > 0))
    seat = next((p["seat"] for p in head["accounts"] if p["account_id"] == account), None)
    return dict(name = names, rule = rule, log = hands), seat


# --- The server ---------------------------------------------------------------------------------------------------------

def _web(url: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(url, data = None if body is None else json.dumps(body).encode(), headers = {
        "User-Agent": AGENT, "Origin": SITE, "Referer": SITE + "/", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout = TIMEOUT) as answer:
        return json.load(answer)


class SignInLost(Exception):
    """The account must be signed in again by its owner."""


class Reader:
    """Reads games one at a time with the account in ``path``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.reads: deque[float] = deque()
        self.version, self.protocol, self.gateways = "", None, []

    @property
    def configured(self) -> bool:
        return self.path.is_file()

    def read(self, link: Link) -> tuple[dict, int | None]:
        with self.lock:
            now = time.time()
            while self.reads and self.reads[0] < now - 86400:
                self.reads.popleft()
            if len(self.reads) >= READS_A_DAY:
                raise PlayerError("log_fetch_quota", "The day's Mahjong Soul reads are used up.")
            if self.reads:
                time.sleep(max(0, self.reads[-1] + SPACING - now))
            self.reads.append(time.time())
            try:
                answer = self.fetch(link.game)
                return convert(self.protocol, answer, link.account)
            except SignInLost as error:
                log.error("Mahjong Soul: the account must be signed in again (%s)", error)
                raise PlayerError("log_fetch_quota", "Mahjong Soul games cannot be read now.") from None
            except (OSError, WebSocketException, urllib.error.URLError) as error:
                log.warning("Mahjong Soul could not be reached: %s", type(error).__name__)
                raise PlayerError("log_fetch_failed", "Mahjong Soul could not be reached.") from None
            except (KeyError, ValueError, IndexError, TypeError) as error:
                # Never the record itself: it is somebody's game.
                log.warning("A Mahjong Soul record could not be converted: %s", type(error).__name__)
                raise PlayerError("log_unsupported", "The record could not be converted.") from None

    def prepare(self) -> None:
        """The game's current version, message definition and gateways."""
        version = _web(f"{SITE}/version.json?randv={time.time_ns()}")["version"]
        if version == self.version:
            return
        # The list of every file the game has is 12 MB: only the one line is kept.
        files = _web(f"{SITE}/resversion{version}.json")["res"]
        definition = _web(f"{SITE}/{files['res/proto/liqi.json']['prefix']}/res/proto/liqi.json")
        settings = _web(f"{SITE}/{files['config.json']['prefix']}/config.json")
        gateways = next(place for place in settings["ip"] if place["name"] == "player")["gateways"]
        self.protocol, self.gateways = Protocol(definition), [g["url"] for g in gateways]
        self.version = version

    def fetch(self, game: str) -> dict:
        self.prepare()
        failed: Exception = OSError("no gateway")
        for gateway in self.gateways:
            try:
                routes = _web(f"{gateway}/api/clientgate/routes?platform=Web&version={self.version}")["data"]["routes"]
                route = min(routes, key = lambda r: (r["state"] != "idle", r["order"]))
                with connect(f"wss://{route['domain']}/gateway", origin = SITE, user_agent_header = AGENT,
                             open_timeout = TIMEOUT, close_timeout = 3, max_size = 32 << 20) as socket:
                    call = _Calls(self.protocol, socket)
                    call("Route", "requestConnection", type = 1, route_id = route["id"], timestamp = int(time.time() * 1000))
                    self.sign_in(call)
                    answer = call("Lobby", "fetchGameRecord", game_uuid = game, client_version_string = self.client)
                    code = (answer["error"] or {}).get("code", 0)
                    if code:
                        log.warning("Mahjong Soul refused a record: %s", code)
                        raise PlayerError("log_not_found", "Mahjong Soul has no such game.")
                    if not answer["data"]:
                        raise PlayerError("log_unsupported", "The record is too old to be read.")
                    return answer
            except (OSError, WebSocketException, urllib.error.URLError) as error:
                failed = error
        raise failed

    @property
    def client(self) -> str:
        return "web-" + self.version.removesuffix(".w")

    def sign_in(self, call: _Calls) -> int:
        """Sign in with the kept token; the account's id."""
        account = json.loads(self.path.read_text())
        # The passport turns the kept token into one for this sign-in.
        passport = _web(f"{PASSPORT}/user/login", dict(uid = account["uid"], token = account["token"], deviceId = account["device"]))
        code = passport.get("accessToken")
        if not code:
            raise SignInLost(f"passport {passport.get('result')}")
        granted = call("Lobby", "oauth2Auth", type = YOSTAR, code = code, uid = account["uid"], client_version_string = self.client)
        token = granted["access_token"]
        if not token:
            raise SignInLost(f"auth {(granted['error'] or {}).get('code')}")
        if not call("Lobby", "oauth2Check", type = YOSTAR, access_token = token)["has_account"]:
            raise SignInLost("the account has no player yet")
        player = call("Lobby", "oauth2Login", type = YOSTAR, access_token = token, reconnect = False,
                      device = dict(platform = "pc", hardware = "pc", os = "mac", is_browser = True, software = "Chrome",
                                    sale_platform = "web", user_agent = AGENT),
                      random_key = account["device"].removeprefix("web|"), client_version = dict(resource = self.version),
                      client_version_string = self.client, currency_platforms = [2], tag = "en")
        if not player["account_id"]:
            raise SignInLost(f"login {(player['error'] or {}).get('code')}")
        return player["account_id"]


class _Calls:
    """Calls over one socket, each answered before the next."""

    def __init__(self, protocol: Protocol, socket) -> None:
        self.protocol, self.socket, self.count = protocol, socket, 0

    def __call__(self, service: str, method: str, **values) -> dict:
        shape = self.protocol.types[service]["methods"][method]
        self.count += 1
        body = self.protocol.encode("Wrapper", dict(name = f".lq.{service}.{method}", data = self.protocol.encode(shape["requestType"], values)))
        self.socket.send(b"\x02" + struct.pack("<H", self.count) + body)
        until = time.monotonic() + TIMEOUT
        while True:
            answer = self.socket.recv(timeout = max(0.01, until - time.monotonic()))
            # Notices to the player (1) come in between.
            if answer[0] == 3 and struct.unpack("<H", answer[1:3])[0] == self.count:
                return self.protocol.decode(shape["responseType"], self.protocol.decode("Wrapper", answer[3:])["data"])


# --- Signing in, by the account's owner -----------------------------------------------------------------------------------

def main() -> None:
    path = Path(sys.argv[1]).expanduser()
    print("작혼 부계정으로 로그인합니다. 게임에 한 번 들어가 닉네임까지 만든 계정이어야 합니다.")
    email = input("부계정 이메일: ").strip()
    asked = _web(f"{PASSPORT}/account/auth_request", dict(account = email, lang = "en"))
    if asked.get("code", asked.get("result")) not in (0, 200):
        sys.exit(f"인증 메일을 보내지 못했습니다: {asked.get('message')} ({asked.get('code', asked.get('result'))})")
    given = _web(f"{PASSPORT}/account/auth_submit", dict(account = email, code = input("메일로 온 코드: ").strip()))
    given = given.get("data") or given
    if not given.get("token") or not given.get("uid"):
        sys.exit("코드가 맞지 않습니다. 처음부터 다시 해 주세요.")
    draft = path.with_suffix(".new")
    draft.unlink(missing_ok = True)
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(dict(uid = str(given["uid"]), token = given["token"], device = f"web|{uuid.uuid4()}"), file)
    try:
        reader = Reader(draft)
        reader.prepare()
        routes = _web(f"{reader.gateways[0]}/api/clientgate/routes?platform=Web&version={reader.version}")["data"]["routes"]
        with connect(f"wss://{routes[0]['domain']}/gateway", origin = SITE, user_agent_header = AGENT, open_timeout = TIMEOUT) as socket:
            call = _Calls(reader.protocol, socket)
            call("Route", "requestConnection", type = 1, route_id = routes[0]["id"], timestamp = int(time.time() * 1000))
            reader.sign_in(call)
    except SignInLost as error:
        draft.unlink()
        sys.exit(f"로그인하지 못했습니다: {error}")
    draft.replace(path)
    print("로그인했습니다.")


if __name__ == "__main__":
    main()
