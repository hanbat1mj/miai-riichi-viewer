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

Chrome runs the game in a profile of its own. A line {"game": id} on the local socket opens that game's link in it, and
the record the game receives comes back as {"log": ..., "seat": ...} or {"error": code}. Nothing is added to the game or
sent to its server. Its traffic is looked at only while a game is being opened, never while its owner signs in, and of
it only the answer that holds the record is kept.
"""

from __future__ import annotations

import base64
from concurrent.futures import Future, ThreadPoolExecutor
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
import urllib.request

from miai.riichi import majsoul
from miai.server.errors import PlayerError

log = logging.getLogger("miai.riichi.majsoul_window")

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OPENING = 45  # seconds the game may take to load and open a record
RECORD = ".lq.Lobby.fetchGameRecord"
SPACING, READS_A_DAY = 5, 100
RESTING = 600  # seconds without a try after the game opened no record: its owner may have to sign in again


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
    """One game at a time, a few a day. The count outlives a restart."""

    def __init__(self, chrome: Chrome, counted: Path, site: str = majsoul.SITE) -> None:
        self.chrome, self.counted, self.site = chrome, counted, site
        self.definitions, self.aside = majsoul.Definitions(), ThreadPoolExecutor(1)
        self.aside.submit(self.definitions.current)  # a first look, so that no visitor waits for it
        self.reads: list[float] = json.loads(counted.read_text()) if counted.is_file() else []
        self.rests_until = 0.0
        self.go("")  # where its owner signs in

    def go(self, query: str) -> None:
        self.chrome("Page.navigate", self.chrome.page, url = f"{self.site}/{query}")

    def read(self, link: majsoul.Link) -> tuple[dict, int | None]:
        now = time.time()
        self.reads = [at for at in self.reads if at > now - 86400]
        if len(self.reads) >= READS_A_DAY:
            raise PlayerError("log_fetch_quota", "The day's Mahjong Soul reads are used up.")
        if now < self.rests_until:
            raise PlayerError("log_fetch_failed", "The game opens no records now.")
        if self.reads:
            time.sleep(min(SPACING, max(0, self.reads[-1] + SPACING - now)))
        self.reads.append(time.time())
        self.counted.write_text(json.dumps(self.reads))
        # The game takes seconds to start: its definition is checked meanwhile.
        definition = self.aside.submit(self.definitions.current)
        answer = self.watch(definition, f"?paipu={link.game}")
        protocol = definition.result()
        self.chrome("Page.navigate", self.chrome.page, url = "about:blank")  # nothing of the game stays open
        return majsoul.convert(protocol, self.record(answer), link.account)

    def watch(self, definition: Future, query: str) -> dict:
        """Open a link and wait for the record the game asks for."""
        asked, seen = set(), []
        while not self.chrome.events.empty():
            self.chrome.events.get()
        self.chrome("Network.enable", self.chrome.page, maxTotalBufferSize = 0)
        try:
            self.go(query)
            until = time.monotonic() + OPENING
            while (left := until - time.monotonic()) > 0:
                try:
                    name, event = self.chrome.events.get(timeout = left)
                except queue.Empty:
                    break
                if name == "closed":
                    raise ChromeLost("closed")
                if name not in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived") or event["response"]["opcode"] != 2:
                    continue
                protocol = definition.result(OPENING)
                frame = base64.b64decode(event["response"]["payloadData"])
                if len(frame) < 3:
                    continue
                key = event["requestId"], struct.unpack("<H", frame[1:3])[0]
                if name.endswith("Sent") and frame[0] == 2:
                    method = protocol.decode("Wrapper", frame[3:])["name"]
                    seen.append(method)
                    if method == RECORD:
                        asked.add(key)
                elif name.endswith("Received") and frame[0] == 3 and key in asked:
                    return protocol.decode("ResGameRecord", protocol.decode("Wrapper", frame[3:])["data"])
        finally:
            if self.chrome.process.poll() is None:
                self.chrome("Network.disable", self.chrome.page)
        self.rests_until = time.time() + RESTING
        # Method names only: they say how far the game came and hold nothing of the account's.
        log.warning("The game asked for no record; it called %s", ", ".join(dict.fromkeys(seen)) or "nothing")
        raise PlayerError("log_fetch_failed", "The game opened no record.")

    def record(self, answer: dict) -> dict:
        code = (answer["error"] or {}).get("code", 0)
        if code:
            log.warning("Mahjong Soul refused a record: %s", code)
            raise PlayerError("log_fetch_quota" if code == 540 else "log_not_found", "Mahjong Soul gave no record.")
        if not answer["data"] and answer.get("data_url"):
            with urllib.request.urlopen(urllib.request.Request(answer["data_url"], headers = {"User-Agent": majsoul.AGENT}), timeout = 20) as file:
                answer["data"] = file.read()
        return answer


def answer(window: Window, line: bytes) -> dict:
    try:
        asked = json.loads(line)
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
        while True:
            asker, _ = listener.accept()
            with asker, asker.makefile("rwb") as stream:
                told = answer(window, stream.readline())
                lost = told.pop("lost", False)
                try:
                    stream.write(json.dumps(told).encode() + b"\n")
                    stream.flush()
                except OSError:
                    pass
            if lost:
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
