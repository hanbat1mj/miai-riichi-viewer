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
"""Room event contracts and same-process delivery. Private views stay in SQLite."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Awaitable, Callable, Protocol

from miai.server.room_store import RoomStore
from miai.server.seats.messages import Resume


@dataclass(frozen = True)
class RoomEvent:
    code: str
    seq: int = 0
    gone: bool = False


def validate_notification(code: str, seq: int, *, gone: bool) -> None:
    if type(code) is not str or not code:
        raise ValueError("Room notifications require a non-empty room code.")
    if not gone and (type(seq) is not int or seq < 0):
        raise ValueError("Room notifications require a non-negative integer seq.")


EventCallback = Callable[[RoomEvent], Awaitable[None]]
ReconnectCallback = Callable[[], Awaitable[None]]


class Subscription(Protocol):
    async def close(self) -> None: ...


ClockDelivery = Callable[[Resume], Awaitable[None]]


class RoomBus(Protocol):
    async def dispatch(self, store: RoomStore, output: int, deliver: ClockDelivery) -> None: ...

    async def publish(self, game: str, code: str, seq: int = 0, *, gone: bool = False) -> None: ...

    async def subscribe(
        self,
        game: str,
        on_event: EventCallback,
        *,
        on_reconnect: ReconnectCallback | None = None,
    ) -> Subscription: ...


class _MemorySubscription:
    def __init__(self, cleanup: Callable[[], None]) -> None:
        self._cleanup = cleanup
        self._closed = False

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._cleanup()


class InProcessNotifications:
    """The gateway subscribes in the same event loop as its local table worker."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[tuple[EventCallback, ReconnectCallback | None]]] = defaultdict(list)

    async def publish(self, game: str, code: str, seq: int = 0, *, gone: bool = False) -> None:
        validate_notification(code, seq, gone = gone)
        event = RoomEvent(code, gone = True) if gone else RoomEvent(code, seq)
        for on_event, _ in list(self._subscribers.get(game, ())):
            await on_event(event)

    async def subscribe(
        self,
        game: str,
        on_event: EventCallback,
        *,
        on_reconnect: ReconnectCallback | None = None,
    ) -> Subscription:
        entry = (on_event, on_reconnect)
        self._subscribers[game].append(entry)

        def _cleanup() -> None:
            entries = self._subscribers.get(game)
            if entries and entry in entries:
                entries.remove(entry)

        return _MemorySubscription(_cleanup)
