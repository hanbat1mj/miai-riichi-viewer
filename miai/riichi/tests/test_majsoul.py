"""Mahjong Soul links and records (miai/riichi/majsoul.py)."""

from __future__ import annotations

import json
import time

import pytest

from miai.riichi import majsoul
from miai.riichi.majsoul import Link, Protocol, Reader, convert, parse_link
from miai.server.errors import PlayerError

GAME = "261119-0a1b2c3d-0a1b-2c3d-4e5f-0a1b2c3d4e5f"


def fields(**named):
    """A message's fields in order; a leading * is a list."""
    return {"fields": {key: {"type": kind.lstrip("*"), "id": number, **({"rule": "repeated"} if kind[0] == "*" else {})}
                       for number, (key, kind) in enumerate(named.items(), 1)}}


TYPES = dict(
    Wrapper = fields(name = "string", data = "bytes"),
    Answer = fields(head = "Head", data = "bytes"),
    Head = fields(config = "Config", accounts = "*Account", result = "End"),
    Account = fields(account_id = "uint32", seat = "uint32", nickname = "string"),
    End = fields(players = "*Player"), Player = fields(seat = "uint32"),
    Config = fields(mode = "Mode", meta = "Meta"), Meta = fields(mode_id = "uint32"),
    Mode = fields(mode = "uint32", detail_rule = "Detail"), Detail = fields(dora_count = "uint32", chuanma = "uint32"),
    GameDetailRecords = fields(records = "*bytes", actions = "*Action"), Action = fields(result = "bytes"),
    RecordNewRound = fields(chang = "uint32", ju = "uint32", ben = "uint32", liqibang = "uint32", scores = "*int32", dora = "string",
                            doras = "*string", tiles0 = "*string", tiles1 = "*string", tiles2 = "*string", tiles3 = "*string"),
    RecordDealTile = fields(seat = "uint32", tile = "string", doras = "*string"),
    RecordDiscardTile = fields(seat = "uint32", tile = "string", is_liqi = "bool", is_wliqi = "bool", moqie = "bool", doras = "*string"),
    RecordChiPengGang = fields(seat = "uint32", type = "uint32", tiles = "*string"),
    RecordAnGangAddGang = fields(seat = "uint32", type = "uint32", tiles = "string", doras = "*string"),
    RecordHule = fields(hules = "*Win", delta_scores = "*int32"),
    Win = fields(seat = "uint32", zimo = "bool", qinjia = "bool", yiman = "bool", count = "uint32", fu = "uint32", fans = "*Fan",
                 li_doras = "*string", point_rong = "uint32", point_zimo_qin = "uint32", point_zimo_xian = "uint32"),
    Fan = fields(id = "uint32", val = "uint32"),
)
PROTOCOL = Protocol({"nested": {"lq": {"nested": TYPES}}})


def wrapped(name, **values):
    return PROTOCOL.encode("Wrapper", dict(name = ".lq." + name, data = PROTOCOL.encode(name, values)))


def answer(*records, **detail):
    head = dict(config = dict(mode = dict(mode = 1, detail_rule = detail), meta = dict(mode_id = 0 if detail else 8)),
                accounts = [dict(account_id = 100 + seat, seat = seat, nickname = "東南西北"[seat]) for seat in (2, 0, 1, 3)],
                result = dict(players = [dict(seat = seat) for seat in range(4)]))
    data = wrapped("GameDetailRecords", actions = [dict(result = record) for record in records])
    return PROTOCOL.decode("Answer", PROTOCOL.encode("Answer", dict(head = head, data = data)))


HAND = ["1m", "2m", "3m", "4m", "0m", "6m", "7m", "8m", "9m", "1p", "1p", "1p", "5z"]
START = wrapped("RecordNewRound", ben = 1, liqibang = 1, scores = [25000, 24000, 25000, 25000], doras = ["1s"], tiles0 = [*HAND, "9s"],
                tiles1 = HAND, tiles2 = HAND, tiles3 = HAND)


def test_a_game_is_written_as_tenhou_does():
    win = dict(fu = 30, count = 2, fans = [dict(id = 10, val = 1), dict(id = 11, val = 1)])
    log, seat = convert(PROTOCOL, answer(
        START, wrapped("RecordDiscardTile", seat = 0, tile = "9s"),
        wrapped("RecordChiPengGang", seat = 2, type = 1, tiles = ["9s", "9s", "9s"]),
        wrapped("RecordDiscardTile", seat = 2, tile = "1m"),
        wrapped("RecordDealTile", seat = 3, tile = "5p"), wrapped("RecordDiscardTile", seat = 3, tile = "5p", moqie = True, is_liqi = True),
        wrapped("RecordDealTile", seat = 0, tile = "9s"),
        wrapped("RecordAnGangAddGang", seat = 0, type = 3, tiles = "1p"),
        wrapped("RecordDealTile", seat = 0, tile = "2z", doras = ["1s", "2s"]), wrapped("RecordDiscardTile", seat = 0, tile = "2z", moqie = True),
        wrapped("RecordHule", delta_scores = [-3300 - 12000, 5300, 0, 12000 - 2000],
                hules = [dict(win, seat = 1, point_rong = 2000, li_doras = []), dict(win, seat = 3, point_rong = 12000, count = 6, li_doras = ["3s"])]),
    ), 102)
    assert seat == 2 and log["name"] == list("東南西北")
    assert log["rule"] == dict(disp = "雀魂東喰赤", aka51 = 1, aka52 = 1, aka53 = 1)
    [hand] = log["log"]
    own = [11, 12, 13, 14, 51, 16, 17, 18, 19, 21, 21, 21, 45]
    assert hand[:4] == [[0, 1, 1], [25000, 24000, 25000, 25000], [31, 32], [33]]
    assert hand[4:16] == [own, [39, 39, 42], [60, "212121a21", 60], own, [], [], own, ["39p3939"], [11], own, [25], ["r60"]]
    assert hand[16][0] == "和了"
    assert [sum(share[seat] for share in hand[16][1::2]) for seat in range(4)] == [-15300, 5300, 0, 10000]
    assert hand[16][2] == [1, 0, 1, "30符2飜2000点", "自風 南(1飜)", "場風 東(1飜)"]
    assert hand[16][4][:4] == [3, 0, 3, "跳満12000点"]


def test_other_modes_are_refused():
    with pytest.raises(PlayerError) as refused:
        convert(PROTOCOL, answer(START, dora_count = 3, chuanma = 1), None)
    assert refused.value.code == "log_unsupported"


def test_links():
    assert parse_link(f"https://mahjongsoul.game.yo-star.com/?paipu={GAME}") == Link(GAME, None)
    shared = parse_link(f"https://game.mahjongsoul.com/?paipu={GAME}_a{((7 * 12345 + 1117113) ^ 86216345) + 1358437}")
    assert shared == Link(GAME, 12345)
    assert parse_link("https://tenhou.net/0/?log=2019050417gm-0029-0000-4f2a8622") is None
    with pytest.raises(PlayerError):
        parse_link("https://game.mahjongsoul.com/?paipu=nothing")


def test_reads_are_counted_and_a_lost_sign_in_is_told_as_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "majsoul.json"
    reader = Reader(path)
    assert not reader.configured
    path.write_text(json.dumps(dict(uid = "1", token = "t", device = "web|d")))
    assert reader.configured
    monkeypatch.setattr(majsoul, "SPACING", 0)

    def lost(game):
        raise majsoul.SignInLost("passport 1")
    monkeypatch.setattr(reader, "fetch", lost)
    with pytest.raises(PlayerError) as refused:
        reader.read(Link(GAME, None))
    assert refused.value.code == "log_fetch_quota"
    reader.reads.extend([time.time()] * majsoul.READS_A_DAY)
    monkeypatch.setattr(reader, "fetch", None)
    with pytest.raises(PlayerError) as refused:
        reader.read(Link(GAME, None))
    assert refused.value.code == "log_fetch_quota"
