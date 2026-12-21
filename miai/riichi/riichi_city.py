"""Riichi City (麻雀一番街) game logs, read by their log id through CityLogs (https://rc.honk.li), which converts
them to tenhou.net/6 JSON.

A log id is 20 characters of base32hex (``0123456789abcdefghij``). The game's share text may add ``@n``, the
viewing seat in the log's East-first order."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from miai.server.errors import PlayerError

LOG_ID = re.compile(r"^\s*([0-9a-v]{20})(?:@([0-3]))?\s*$")
CITYLOGS = "https://rc.honk.li/api/log"
TIMEOUT_SECONDS = 20


def parse_id(text: str) -> tuple[str, int | None] | None:
    """The log id and seat pasted text names, or None when it is not a Riichi City log id."""

    found = LOG_ID.match(text)
    if found is None:
        return None
    return found.group(1), None if found.group(2) is None else int(found.group(2))


def fetch(log_id: str) -> dict:
    """The tenhou.net/6 log CityLogs converts the game to."""

    body = urllib.parse.urlencode({"log_id": log_id}).encode()
    request = urllib.request.Request(CITYLOGS, data = body, method = "POST",
                                     headers = {"User-Agent": "miai-riichi-viewer"})
    try:
        with urllib.request.urlopen(request, timeout = TIMEOUT_SECONDS) as answer:
            text = answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code in (400, 404, 422):
            raise PlayerError("log_not_found", f"CityLogs has no game {log_id}.") from None
        raise PlayerError("log_fetch_failed", f"CityLogs answered {error.code}.") from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise PlayerError("log_fetch_failed", f"CityLogs could not be reached: {error}.") from None
    try:
        log = json.loads(text)
    except ValueError:
        raise PlayerError("log_fetch_failed", "CityLogs did not answer with a game log.") from None
    if not isinstance(log, dict) or not isinstance(log.get("log"), list):
        raise PlayerError("log_fetch_failed", "CityLogs did not answer with a game log.")
    return log
