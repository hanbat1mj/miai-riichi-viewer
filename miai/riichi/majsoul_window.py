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
"""The Mahjong Soul window: the game itself, signed in by its owner, opening the games asked for.

    python -m miai.riichi.majsoul_window PROFILE SOCKET

Chrome runs the game in a profile of its own. A line {"game": id} on the local socket opens that game in it, and the
record the game receives comes back as {"log": ..., "seat": ...} or {"error": code}. {"warm": true} opens the game ahead
of a link. While it is open, a link is typed into the game's own box for links; otherwise the game is started with it.
Unused for a while, the game is closed.

Nothing is sent to the game's server but what the game itself sends. Its traffic is looked at only while a game is open
for reading, never while its owner signs in, and of it only the names of the calls and the answer that holds the record.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import logging
import os
from pathlib import Path
import queue
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from miai.riichi import majsoul
from miai.server.errors import PlayerError

log = logging.getLogger("miai.riichi.majsoul_window")

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OPENING = 45  # seconds the game may take to load and open a record
RECORD = ".lq.Lobby.fetchGameRecord"
SPACING, READS_A_DAY = 5, 100
RESTING = 600  # seconds without a try after the game opened no record: its owner may have to sign in again
REFUSED = 540  # the game's own code for asking for too many records
REFUSED_REST, LONGEST_REST = 600, 4 * 3600  # seconds without a try after that, doubled with each refusal in a row
IDLE = 1800  # seconds without a visitor after which the game is closed
# Where a person clicks, on the game's own 1600 by 900 picture.
LOGS, OTHER_LOGS, LINK_BOX, CONFIRM, LEAVE = (1152, 848), (1422, 79), (800, 383), (800, 599), (1529, 61)
LOGS_LISTED = ".lq.Lobby.fetchGameRecordListV2"
GAME = re.compile(r"[0-9a-z]{6}(?:-[0-9a-z]{8})(?:-[0-9a-z]{4}){3}-[0-9a-z]{12}")


class ChromeLost(OSError):
    """The window is gone or does not answer; it has to be started again."""


class Chrome:
    """Chrome over its own pipe: no port another program could reach."""

    def __init__(self, profile: Path, *flags: str) -> None:
        profile.mkdir(mode = 0o700, parents = True, exist_ok = True)
        theirs_in, ours_out = os.pipe()
        ours_in, theirs_out = os.pipe()
        self.process = subprocess.Popen(
            ["/bin/bash", "-c", f'exec "$0" "$@" 3<&{theirs_in} 4>&{theirs_out}', CHROME, "--remote-debugging-pipe",
             f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--mute-audio", "--window-size=1100,720",
             "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
             *flags, "about:blank"],
            pass_fds = (theirs_in, theirs_out), stdin = subprocess.DEVNULL, stdout = subprocess.DEVNULL, stderr = subprocess.DEVNULL)
        os.close(theirs_in)
        os.close(theirs_out)
        self.out, self.incoming = os.fdopen(ours_out, "wb", 0), os.fdopen(ours_in, "rb")
        self.numbers, self.answers = itertools.count(1), {}
        self.events: queue.Queue = queue.Queue()
        threading.Thread(target = self._listen, daemon = True).start()
        pages = self("Target.getTargets")["targetInfos"]
        page = next(p["targetId"] for p in pages if p["type"] == "page")
        self.page = self("Target.attachToTarget", targetId = page, flatten = True)["sessionId"]

    def _listen(self) -> None:
        kept = b""
        while chunk := self.incoming.read1(1 << 20):
            *whole, kept = (kept + chunk).split(b"\0")
            for message in map(json.loads, whole):
                waiting = self.answers.pop(message.get("id"), None)
                if waiting is not None:
                    waiting.put(message)
                elif "method" in message:
                    self.events.put((message["method"], message.get("params", {})))
        self.events.put(("closed", {}))
        for waiting in list(self.answers.values()):
            waiting.put({"error": "closed"})

    def __call__(self, method: str, session: str | None = None, **params) -> dict:
        number, waiting = next(self.numbers), queue.Queue()
        self.answers[number] = waiting
        asked = dict(id = number, method = method, params = params, **({"sessionId": session} if session else {}))
        try:
            self.out.write(json.dumps(asked).encode() + b"\0")
            answer = waiting.get(timeout = 20)
        except (OSError, queue.Empty):
            raise ChromeLost(method) from None
        if "error" in answer:
            raise ChromeLost(method)
        return answer["result"]


class Window:
    """One game at a time, a few a day. The count, and the rest after a refusal, outlive a restart."""

    def __init__(self, chrome: Chrome, counted: Path, site: str = majsoul.SITE) -> None:
        self.chrome, self.counted, self.site = chrome, counted, site
        self.definitions, self.aside = majsoul.Definitions(), ThreadPoolExecutor(1)
        self.definition = self.aside.submit(self.definitions.current)  # a first look, so that no visitor waits for it
        self.reads: list[float] = json.loads(counted.read_text()) if counted.is_file() else []
        self.rests_until = self.used = 0.0
        self.refused_file = counted.with_name("refused.json")
        refused = json.loads(self.refused_file.read_text()) if self.refused_file.is_file() else {}
        self.refusals, self.refused_until = refused.get("in_a_row", 0), refused.get("until", 0.0)
        self.open = False  # the game runs, and its traffic is looked at
        self.ready = False  # its box for links stands open and empty
        self.replaying: str | None = None  # how the replay on screen was opened
        self.asked: dict = {}

    # What a visitor asks

    def read(self, link: majsoul.Link) -> tuple[dict, int | None]:
        now = time.time()
        self.reads = [at for at in self.reads if at > now - 86400]
        if len(self.reads) >= READS_A_DAY:
            raise PlayerError("log_fetch_quota", "The day's Mahjong Soul reads are used up.")
        if now < self.refused_until:
            raise PlayerError("log_fetch_resting", "Mahjong Soul gives no records for now.")
        if now < self.rests_until:
            raise PlayerError("log_fetch_failed", "The game opens no records now.")
        if self.reads:
            time.sleep(min(SPACING, max(0, self.reads[-1] + SPACING - now)))
        self.reads.append(time.time())
        self.counted.write_text(json.dumps(self.reads))
        self.used = time.time()
        answer = self.type_link(link.game) if self.ready else None
        if answer is None:
            answer = self.start(f"?paipu={link.game}")
        if (answer["head"] or {}).get("uuid", link.game) != link.game:
            raise PlayerError("log_fetch_failed", "The game opened another record.")
        return majsoul.convert(self.definition.result(), self.record(answer), link.account)

    def warm(self) -> None:
        """Somebody may ask soon."""
        self.used = time.time()
        if self.open or self.used < max(self.rests_until, self.refused_until):
            return
        self.start("")
        time.sleep(2)  # the lobby comes into view
        self.to_the_box(from_lobby = True)

    def settle(self) -> None:
        """After an answer: back from the replay to the box for links, for whoever comes next."""
        how, self.replaying = self.replaying, None
        if how is None:
            return
        if self.until(15, lambda kind, what, _: kind == "told" and what == "paipu_loading_end"):
            time.sleep(0.5)
            self.click(LEAVE)
            time.sleep(4)
            self.to_the_box(from_lobby = how == "start")
        else:
            self.close()

    def close_unused(self) -> None:
        if self.open and time.time() - self.used > IDLE:
            self.close()

    # The game

    def start(self, query: str) -> dict | None:
        """Start the game: with a link, the record it opens; without, once it is signed in."""
        self.ready, self.replaying = False, None
        self.definition = self.aside.submit(self.definitions.current)  # checked while the game takes its seconds to start
        if not self.open:
            self.chrome("Network.enable", self.chrome.page, maxTotalBufferSize = 0)
            self.open = True
        self.forget()
        self.chrome("Page.navigate", self.chrome.page, url = f"{self.site}/{query}")
        seen: list[str] = []

        def done(kind: str, what: str, data: bytes | None):
            if kind == "asked":
                seen.append(what)
            if query:
                return kind == "answered" and what == RECORD and self.definition.result().decode("ResGameRecord", data)
            return kind == "told" and what == "login_loading_end"

        answer = self.until(OPENING, done)
        if answer:
            self.replaying = "start" if query else None
            return answer
        # Its owner may have to sign in: the game stays on screen for that, and nobody looks.
        self.chrome("Network.disable", self.chrome.page)
        self.open = False
        self.rests_until = time.time() + RESTING
        # Method names only: they say how far the game came and hold nothing of the account's.
        log.warning("The game came to no record; it called %s", ", ".join(dict.fromkeys(seen)) or "nothing")
        raise PlayerError("log_fetch_failed", "The game opened no record.")

    def close(self) -> None:
        self.ready, self.replaying = False, None
        if self.open:
            self.chrome("Network.disable", self.chrome.page)
            self.open = False
        self.chrome("Page.navigate", self.chrome.page, url = "about:blank")

    def to_the_box(self, *, from_lobby: bool) -> None:
        """Open the game's box for links. Whatever stands in the way, the game is closed and starts anew with the next link."""
        self.forget()
        if from_lobby:
            self.click(LOGS)
            if not self.until(5, lambda kind, what, _: kind == "asked" and what == LOGS_LISTED):
                log.info("The game's list of logs did not open")
                return self.close()
            time.sleep(1.5)
        self.click(OTHER_LOGS)
        time.sleep(1)
        self.click(LINK_BOX)
        time.sleep(0.5)
        self.ready = self.typed() == ""
        if not self.ready:
            log.info("The game's box for links did not open")
            self.close()

    def type_link(self, game: str) -> dict | None:
        """The record of a link typed into the box, or None when the game did not take it."""
        self.ready = False
        self.forget()
        link = f"{majsoul.SITE}/?paipu={game}"
        if self.typed() != "":
            return None
        self.chrome("Input.insertText", self.chrome.page, text = link)
        time.sleep(0.3)  # a few of the game's frames
        if self.typed() != link:
            return None
        self.click(CONFIRM)
        if not self.until(3, lambda kind, what, _: kind == "asked" and what == RECORD):
            log.info("The game did not take a typed link")
            return None
        answer = self.until(15, lambda kind, what, data: kind == "answered" and what == RECORD
                            and self.definition.result().decode("ResGameRecord", data))
        self.replaying = "box" if answer else None
        return answer or None

    def typed(self) -> str | None:
        """What the game's text field holds, None when none is being typed in."""
        field = "(a => a && a.tagName === 'TEXTAREA' ? a.value : null)(document.activeElement)"
        return self.look(field)

    def look(self, expression: str):
        return self.chrome("Runtime.evaluate", self.chrome.page, expression = expression, returnByValue = True)["result"].get("value")

    def click(self, place: tuple[int, int]) -> None:
        wide, high = self.look("[innerWidth, innerHeight]")
        scale = min(wide / 1600, high / 900)  # the picture keeps its shape within the window
        x, y = (wide - 1600 * scale) / 2 + place[0] * scale, (high - 900 * scale) / 2 + place[1] * scale
        for kind, more in (("mouseMoved", {}), ("mousePressed", dict(button = "left", clickCount = 1)),
                           ("mouseReleased", dict(button = "left", clickCount = 1))):
            self.chrome("Input.dispatchMouseEvent", self.chrome.page, type = kind, x = x, y = y, **more)
            time.sleep(0.05)

    # What the game does

    def forget(self) -> None:
        self.asked.clear()
        while not self.chrome.events.empty():
            self.heard(*self.chrome.events.get())

    def until(self, seconds: float, done):
        """The first true answer of ``done`` to what the game does, None when the time is up."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            try:
                heard = self.heard(*self.chrome.events.get(timeout = left))
            except queue.Empty:
                break
            if heard is not None and (answer := done(*heard)):
                return answer
        return None

    def heard(self, name: str, event: dict) -> tuple[str, str, bytes | None] | None:
        """An event as ("asked", call), ("answered", call, its answer) or ("told", what the game reports of itself)."""
        if name == "closed":
            raise ChromeLost("closed")
        if name == "Network.requestWillBeSent":
            parts = urllib.parse.urlsplit(event["request"]["url"])
            if "/logstores/" not in parts.path:
                return None
            try:
                return "told", str(json.loads(urllib.parse.parse_qs(parts.query)["content"][0]).get("type")), None
            except (KeyError, ValueError, AttributeError):
                return None
        if name not in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived") or event["response"]["opcode"] != 2:
            return None
        frame = base64.b64decode(event["response"]["payloadData"])
        if len(frame) < 3:
            return None
        key = event["requestId"], struct.unpack("<H", frame[1:3])[0]
        protocol = self.definition.result(OPENING)
        if name.endswith("Sent") and frame[0] == 2:
            self.asked[key] = protocol.decode("Wrapper", frame[3:])["name"]
            return "asked", self.asked[key], None
        if name.endswith("Received") and frame[0] == 3 and key in self.asked:
            call = self.asked.pop(key)
            return "answered", call, protocol.decode("Wrapper", frame[3:])["data"] if call == RECORD else None
        return None

    def record(self, answer: dict) -> dict:
        code = (answer["error"] or {}).get("code", 0)
        if code:
            log.warning("Mahjong Soul refused a record: %s", code)
            if code == REFUSED:
                self.rest()
            self.close()  # the game shows an error over its box
            if code == REFUSED:
                raise PlayerError("log_fetch_resting", "Mahjong Soul gives no records for now.")
            raise PlayerError("log_not_found", "Mahjong Soul gave no record.")
        if self.refusals:
            self.refusals, self.refused_until = 0, 0.0
            self.refused_file.unlink(missing_ok = True)
        if not answer["data"] and answer.get("data_url"):
            with urllib.request.urlopen(urllib.request.Request(answer["data_url"], headers = {"User-Agent": majsoul.AGENT}), timeout = 20) as file:
                answer["data"] = file.read()
        return answer

    def rest(self) -> None:
        """Too many records were asked for: ask for none for a while, longer each time it happens again."""
        seconds = min(REFUSED_REST * 2 ** self.refusals, LONGEST_REST)
        self.refusals, self.refused_until = self.refusals + 1, time.time() + seconds
        self.refused_file.write_text(json.dumps(dict(in_a_row = self.refusals, until = self.refused_until)))
        log.warning("No record is asked for in the next %d minutes", seconds // 60)


def answer(window: Window, line: bytes) -> dict:
    try:
        asked = json.loads(line)
        if asked.get("warm"):
            return dict(warm = True)
        if GAME.fullmatch(asked["game"]) is None:
            raise PlayerError("link_unrecognized", "That names no game.")
        log_, seat = window.read(majsoul.Link(asked["game"], asked.get("account")))
        return dict(log = log_, seat = seat)
    except PlayerError as error:
        return dict(error = error.code)
    except OSError as error:
        log.warning("A game could not be read: %s", type(error).__name__)
        return dict(error = "log_fetch_failed", lost = isinstance(error, ChromeLost))
    except Exception as error:
        # Never the record itself: it is somebody's game.
        log.warning("A record could not be converted: %s", type(error).__name__)
        return dict(error = "log_unsupported")


def serve(window: Window, path: Path) -> None:
    """Answer until the window is lost."""
    path.unlink(missing_ok = True)
    with socket.socket(socket.AF_UNIX) as listener:
        old = os.umask(0o177)
        listener.bind(str(path))
        os.umask(old)
        listener.listen(8)
        listener.settimeout(60)
        while True:
            try:
                asker, _ = listener.accept()
            except TimeoutError:
                asker = None
            told = {}
            if asker is not None:
                asker.settimeout(5)
                with asker, asker.makefile("rwb") as stream:
                    try:
                        told = answer(window, stream.readline())
                        stream.write(json.dumps({k: v for k, v in told.items() if k != "lost"}).encode() + b"\n")
                        stream.flush()
                    except OSError:
                        pass
            if told.get("lost"):
                return
            try:
                if asker is None:
                    window.close_unused()
                elif told.get("warm"):
                    window.warm()
                else:
                    window.settle()
            except PlayerError:
                pass  # told in the log
            except ChromeLost:
                return


if __name__ == "__main__":
    logging.basicConfig(level = logging.INFO, format = "%(asctime)s %(message)s")
    profile, path = Path(sys.argv[1]), Path(sys.argv[2])
    chrome = Chrome(profile)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    threading.Thread(target = lambda: (chrome.process.wait(), os._exit(1)), daemon = True).start()
    try:
        serve(Window(chrome, profile / "reads.json"), path)
    finally:
        path.unlink(missing_ok = True)
        chrome.process.terminate()
        chrome.process.wait(15)
