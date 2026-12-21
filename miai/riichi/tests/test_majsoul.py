"""Mahjong Soul links and records (miai/riichi/majsoul.py)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import queue
import tempfile
import threading
import time
from types import SimpleNamespace
import urllib.parse

import pytest

from miai.riichi import majsoul, majsoul_window
from miai.riichi.majsoul import Link, Protocol, Reader, convert, parse_link
from miai.server.errors import PlayerError

GAME = "261119-0a1b2c3d-0a1b-2c3d-4e5f-0a1b2c3d4e5f"


def fields(**named):
    """A message's fields in order; a leading * is a list."""
    return {"fields": {key: {"type": kind.lstrip("*"), "id": number, **({"rule": "repeated"} if kind[0] == "*" else {})}
                       for number, (key, kind) in enumerate(named.items(), 1)}}


TYPES = dict(
    Wrapper = fields(name = "string", data = "bytes"),
    Error = fields(code = "uint32"),
    ResGameRecord = fields(error = "Error", head = "Head", data = "bytes"),
    Head = fields(uuid = "string", config = "Config", accounts = "*Account", result = "End"),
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


def raw(*records, **detail):
    head = dict(uuid = GAME, config = dict(mode = dict(mode = 1, detail_rule = detail), meta = dict(mode_id = 0 if detail else 8)),
                accounts = [dict(account_id = 100 + seat, seat = seat, nickname = "東南西北"[seat]) for seat in (2, 0, 1, 3)],
                result = dict(players = [dict(seat = seat) for seat in range(4)]))
    data = wrapped("GameDetailRecords", actions = [dict(result = record) for record in records])
    return dict(head = head, data = data)


def answer(*records, **detail):
    return PROTOCOL.decode("ResGameRecord", PROTOCOL.encode("ResGameRecord", raw(*records, **detail)))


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


class Game:
    """Stands in for Chrome and the game in it. ``record``: what it receives for a link, None when nobody is signed in."""

    page = "page"

    def __init__(self, record):
        self.record, self.events, self.process, self.calls = record, queue.Queue(), self, []
        self.field, self.blocked, self.started = None, False, []

    def poll(self):
        return None

    def frame(self, name, data, request = "1"):
        self.events.put((f"Network.webSocketFrame{name}", dict(requestId = request, response = dict(opcode = 2, payloadData = base64.b64encode(data).decode()))))

    def call(self, name):
        self.frame("Sent", b"\x02\x05\x00" + PROTOCOL.encode("Wrapper", dict(name = ".lq.Lobby." + name, data = b"")))

    def tell(self, what):
        content = urllib.parse.quote(json.dumps(dict(type = what)))
        self.events.put(("Network.requestWillBeSent", dict(request = dict(url = f"https://log.example/logstores/client/track?content={content}"))))

    def replay(self):
        self.call("fetchGameRecord")
        self.frame("Received", b"\x03\x05\x00" + PROTOCOL.encode("Wrapper", dict(name = "", data = b"other")), "2")
        self.frame("Received", b"\x01notice")
        self.frame("Received", b"\x03\x05\x00" + PROTOCOL.encode("Wrapper", dict(name = "", data = self.record)))
        self.tell("paipu_loading_end")

    def click(self, place):
        if self.blocked:
            return
        if place == majsoul_window.LOGS:
            self.call("fetchGameRecordListV2")
        elif place == majsoul_window.LINK_BOX:
            self.field = ""
        elif place == majsoul_window.CONFIRM and self.field == f"{majsoul.SITE}/?paipu={GAME}":
            self.field = None
            self.replay()

    def __call__(self, method, session = None, **params):
        self.calls.append(method)
        if method == "Page.navigate":
            self.started.append(params["url"])
            self.field = None
            if self.record is not None and params["url"].startswith(majsoul.SITE):
                self.replay() if "paipu=" in params["url"] else self.tell("login_loading_end")
        elif method == "Input.dispatchMouseEvent" and params["type"] == "mousePressed":
            self.click((params["x"], params["y"]))
        elif method == "Input.insertText":
            self.field += params["text"]
        elif method == "Runtime.evaluate":
            return dict(result = dict(value = [1600, 900] if "innerWidth" in params["expression"] else self.field))
        return {}


DRAWN = [START, wrapped("RecordDiscardTile", seat = 0, tile = "9s"), wrapped("RecordHule", delta_scores = [-1000, 1000, 0, 0], hules = [
    dict(seat = 1, fu = 30, count = 1, fans = [dict(id = 12, val = 1)], li_doras = [], point_rong = 1000)])]


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(majsoul_window, "time", SimpleNamespace(time = time.time, monotonic = time.monotonic, sleep = lambda seconds: None))
    monkeypatch.setattr(majsoul_window, "OPENING", 0.2)
    monkeypatch.setattr(majsoul.Definitions, "current", lambda self: PROTOCOL)
    record = PROTOCOL.encode("ResGameRecord", raw(*DRAWN))
    return majsoul_window.Window(Game(record), tmp_path / "reads.json")


START_LINK, LOBBY, BLANK = f"{majsoul.SITE}/?paipu={GAME}", f"{majsoul.SITE}/", "about:blank"


def test_an_open_game_takes_links_without_starting_again(window):
    window.warm()
    assert window.ready and window.chrome.started == [LOBBY]
    for _ in range(2):
        log, seat = window.read(Link(GAME, 102))
        assert seat == 2 and len(log["log"]) == 1
        window.settle()
        assert window.ready
    window.warm()  # open already
    assert window.chrome.started == [LOBBY]
    window.used = 0.0
    window.close_unused()
    assert window.chrome.started == [LOBBY, BLANK] and not window.open
    window.read(Link(GAME, None))
    window.settle()
    assert window.ready and window.chrome.started[2:] == [START_LINK]


def test_a_game_that_takes_no_clicks_is_started_with_the_link(window):
    window.warm()
    window.chrome.blocked = True  # something came up over the box
    assert window.read(Link(GAME, None))[0]["log"]
    assert window.chrome.started == [LOBBY, START_LINK]
    window.settle()
    assert not window.open and window.chrome.started[-1] == BLANK


def test_a_refused_record_closes_the_game(window):
    window.warm()
    window.chrome.record = PROTOCOL.encode("ResGameRecord", dict(error = dict(code = 1203)))
    with pytest.raises(PlayerError) as refused:
        window.read(Link(GAME, None))
    window.settle()
    assert refused.value.code == "log_not_found" and window.chrome.started[-1] == BLANK


def test_too_many_reads_are_followed_by_a_rest_that_grows(window, monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(majsoul_window.time, "time", lambda: now[0])
    given, line = window.chrome.record, json.dumps(dict(game = GAME)).encode()
    window.chrome.record = PROTOCOL.encode("ResGameRecord", dict(error = dict(code = majsoul_window.REFUSED)))
    window.warm()
    for minutes in (10, 20, 40, 80, 160, 240, 240):
        assert majsoul_window.answer(window, line) == dict(error = "log_fetch_resting")
        window.settle()
        started, reads = list(window.chrome.started), len(window.reads)
        assert started[-1] == BLANK and not window.open
        now[0] += minutes * 60 - 1
        window = majsoul_window.Window(window.chrome, window.counted)  # a restart forgets none of it
        assert majsoul_window.answer(window, line) == dict(error = "log_fetch_resting")
        window.warm()
        assert window.chrome.started == started and len(window.reads) == reads
        now[0] += 2
    window.chrome.record = given
    assert "log" in majsoul_window.answer(window, line)
    window.settle()
    window.chrome.record = PROTOCOL.encode("ResGameRecord", dict(error = dict(code = majsoul_window.REFUSED)))
    majsoul_window.answer(window, line)
    assert window.refused_until == now[0] + majsoul_window.REFUSED_REST


def test_a_lost_sign_in_leaves_the_game_to_its_owner(window):
    window.chrome.record = None
    with pytest.raises(PlayerError):
        window.warm()
    assert window.chrome.started == [LOBBY] and window.chrome.calls[-1] == "Network.disable"
    window.warm()  # resting
    window.close_unused()
    assert window.chrome.started == [LOBBY]


def test_the_server_is_answered_by_the_window(window, monkeypatch):
    with tempfile.TemporaryDirectory(dir = "/tmp") as folder:  # a socket's path is short
        path = Path(folder) / "s"
        threading.Thread(target = majsoul_window.serve, args = (window, path), daemon = True).start()
        while not path.exists():
            time.sleep(0.01)
        reader = Reader(path)
        log, seat = reader.read(Link(GAME, 101))
        assert seat == 1 and log["log"][0][16][0] == "和了"
        window.chrome.record, window.chrome.blocked = None, True
        for _ in range(2):  # the second time the window rests
            with pytest.raises(PlayerError) as refused:
                reader.read(Link(GAME, None))
            assert refused.value.code == "log_fetch_failed"
        assert len(window.reads) == 2
        for _ in range(majsoul.WAITING):
            reader.places.acquire()
        with pytest.raises(PlayerError) as refused:
            reader.read(Link(GAME, None))
        assert refused.value.code == "log_fetch_busy"
    with pytest.raises(PlayerError) as refused:
        Reader(path).read(Link(GAME, None))
    assert refused.value.code == "log_fetch_failed"


def test_reads_are_counted_across_restarts(window):
    window.reads = [time.time()] * (majsoul_window.READS_A_DAY - 1)
    window.read(Link(GAME, None))
    again = majsoul_window.Window(window.chrome, window.counted)
    assert majsoul_window.answer(again, json.dumps(dict(game = GAME)).encode()) == dict(error = "log_fetch_quota")


def test_the_window_opens_games_only(window):
    before = len(window.chrome.calls)
    assert majsoul_window.answer(window, b'{"game": "../elsewhere"}') == dict(error = "link_unrecognized")
    assert len(window.chrome.calls) == before
