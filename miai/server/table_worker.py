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
"""Shared lifecycle wrapper for SQLite-backed live-table broker workers.

Every game's ``*-table`` worker wraps its :class:`~miai.server.broker.worker.Worker` with
durable room recovery, observation and idle-room sweeping.
A room an internal
error interrupts stalls (:class:`Stalls`): it is kept exactly as stored and served again once it can be.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import time
from typing import Any, Awaitable, Callable, Generic, Protocol, TypeVar

from miai.server.broker.client import BrokerUnavailable
from miai.server.broker.messages import Message
from miai.server.broker.schemas import PROBE
from miai.server.broker.worker import Forwarded, PROBE_HANDLER, RoomHandler, STORAGE_ERRORS, Worker
from miai.server.errors import PlayerError
from miai.server.seats.messages import Resume
from miai.server.seats.turns import STALL_RETRY_SECONDS, Submitted, resume_handler
from miai.server.room_bus import RoomBus
from miai.server.faults import Faults, place_of
from miai.server.room_store import RoomChanged, RoomStore

log = logging.getLogger("miai.server.table_worker")

T = TypeVar("T")

OBSERVATION_SECONDS = 10.0
# What a player's move on a stalled room is refused with.
STALLED = "The table is being repaired; it goes on as soon as it is fixed."
# What a request on a room can fail with that is no fault of the room: the player's own refusal, the broker away, or
# the room taken over by another worker.
NOT_THE_ROOMS = (PlayerError, BrokerUnavailable, RoomChanged, Submitted, *STORAGE_ERRORS)


def stored_evidence(code: str, read: Callable[[str], dict]) -> dict:
    """The stored room, as a fault's evidence. On an error path the store may be what failed: a read that fails is named
    in its place, so the fault is recorded either way."""
    try:
        return read(code)
    except Exception as unreadable:
        return dict(code = code, unreadable = f"{type(unreadable).__name__}: {unreadable}")


@dataclass(frozen = True)
class _Stall:
    fault: tuple[str, str]  # its kind and error, reported once
    retry_at: float


class Stalls:
    """The rooms an internal error stalled in this worker (AGENTS.md principle 1). A stalled room is never deleted,
    ended or marked: the worker forgets its copy on a failed transition, each distinct fault (kind and error) is
    reported once, recovery tries the room again after ``STALL_RETRY_SECONDS``, its player's next move tries it at
    once, and the first worker that can rebuild it resumes it from its journal."""

    def __init__(self, faults: Faults, logger: logging.Logger) -> None:
        self.faults = faults
        self.log = logger
        self._rooms: dict[str, _Stall] = {}

    def note(self, code: str, kind: str, error: Exception, evidence: Callable[[str], dict]) -> None:
        fault = (kind, f"{type(error).__name__}: {error}")
        stalled = self._rooms.get(code)
        if stalled is None or stalled.fault != fault:
            self.log.error("Room %s stalled on an error.", code, exc_info = error)
            self.faults.record(kind, f"Room {code}: {fault[1]}", evidence = stored_evidence(code, evidence),
                               place = place_of(error))
        self._rooms[code] = _Stall(fault, time.monotonic() + STALL_RETRY_SECONDS)

    def waiting(self, code: str) -> bool:
        """Whether recovery leaves the room until its next try."""
        stalled = self._rooms.get(code)
        return stalled is not None and time.monotonic() < stalled.retry_at

    def clear(self, code: str) -> None:
        self._rooms.pop(code, None)


class Stalling(Protocol):
    async def stall(self, code: str, kind: str, error: Exception) -> None: ...


class RoomCache(Protocol):
    store: RoomStore

    async def discard(self, code: str) -> None: ...


async def deliver(
    service: RoomCache, code: str, run: Callable[..., Awaitable[T]], *args: object,
) -> T:
    """Serialize commands for a room and recompute after a racing background commit.

    The lock spans one delivery only. No SQLite write transaction crosses an await.
    A retry reads the new frame and its still-current decision window.
    """
    async with service.store.db.exclusive("room:" + code):
        while True:
            try:
                return await run(*args)
            except RoomChanged:
                continue
            except STORAGE_ERRORS:
                # In-memory play can advance before a frame commits. Redelivery must
                # rebuild from SQLite even if the durable revision did not change.
                await service.discard(code)
                raise


async def serving(service: Stalling, code: str, work: Awaitable[T]) -> T:
    """Stall on a game fault. Leave storage or broker failures for redelivery."""

    try:
        return await work
    except NOT_THE_ROOMS:
        raise
    except Exception as error:
        # Seats closed side by side fail together, as a group: one of these alone is no fault of the room either.
        if isinstance(error, ExceptionGroup) and error.split(NOT_THE_ROOMS)[1] is None:
            raise
        await service.stall(code, "table_move_failed", error)
        raise PlayerError("move_failed", STALLED) from None


class TableActions(Stalling, RoomCache, Protocol):
    bus: RoomBus

    async def resume(self, body: Resume) -> None: ...

    async def handle_action(
        self, *, command_id: str, code: str, seat: str, action: Any, decision_key: str,
    ) -> dict: ...


Service = TypeVar("Service", bound = TableActions)


class TableHandler(Generic[Service]):
    """Serialize each delivery on its room and resolve player inputs from the committed submission."""

    kind: str
    openings: tuple[type, ...]

    def __init__(self, service: Service) -> None:
        self.service = service

    def handlers(self) -> dict:
        store = self.service.store
        return {PROBE: PROBE_HANDLER, self.kind: RoomHandler(self.run, store.commands, self.notify, self.invalid_move),
                store.resume_kind: resume_handler(self.service)}

    async def notify(self, message: Message, answer: dict) -> None:
        raise NotImplementedError

    async def run(self, message: Message, id: str) -> dict | Forwarded:
        args = message.body.args
        if isinstance(args, self.openings):
            return await self._run(message, id)
        return await deliver(self.service, args.code, self._run, message, id)

    async def _run(self, message: Message, id: str) -> dict | Forwarded:
        raise NotImplementedError

    async def invalid_move(self, submission: str) -> None:
        store = self.service.store
        async with store.db.exclusive(submission):
            code = await asyncio.to_thread(store.invalid_move, submission)
        if code is not None:
            await self.service.bus.publish(store.game, code)

    async def action(self, code: str, id: str) -> dict:
        move = await asyncio.to_thread(self.service.store.move, code, id)
        return await serving(self.service, code, self.service.handle_action(
            command_id = id, code = code, seat = move.seat, action = move.action, decision_key = move.decision_key,
        ))


class ClockedTables:
    """Advance due rooms one delivery at a time.

    Only confirmed broker deliveries execute game code. Local tasks accelerate
    publication. The shared outbox owns delivery even if the producer exits.
    """

    store: RoomStore
    bus: RoomBus
    stalls: Stalls
    _drives: dict[str, asyncio.Task]
    _drive_again: set[str]

    async def discard(self, code: str) -> None:
        """Evict an interrupted reconstruction while retaining its authoritative journal."""
        raise NotImplementedError

    def _room_evidence(self, code: str) -> dict:
        raise NotImplementedError

    async def stall(self, code: str, kind: str, error: Exception) -> None:
        await self.discard(code)
        self.stalls.note(code, kind, error, self._room_evidence)
        await self._retry(code)

    def _schedule_drive(self, code: str) -> None:
        if code in self._drives:
            self._drive_again.add(code)
            return

        async def publish() -> None:
            try:
                alarm = await asyncio.to_thread(self.store.alarm, code)
                if alarm is not None:
                    await self.bus.dispatch(self.store, alarm["output"], self.resume)
            finally:
                if self._drives.get(code) is asyncio.current_task():
                    self._drives.pop(code)
                    if code in self._drive_again:
                        self._drive_again.discard(code)
                        self._schedule_drive(code)

        self._drives[code] = asyncio.create_task(publish())

    async def resume(self, body: Resume) -> None:
        await deliver(self, body.code, self._resume_current, body)

    async def _resume_current(self, body: Resume) -> None:
        row = await asyncio.to_thread(self.store.get, body.code)
        if row is None or row.created_at != body.created or row.state != "active":
            return
        if body.lane == "clock":
            await self._tick(body)
        else:
            await self._resume_decision(body)

    async def _resume_decision(self, body: Resume) -> None:
        raise NotImplementedError

    async def _tick(self, body: Resume) -> None:
        alarm = await asyncio.to_thread(self.store.alarm, body.code)
        if alarm is None or alarm["id"] != int(body.hand):
            return
        try:
            await self._advance(body.code)
        except Submitted:
            # A decision, or the next clock, is durable before a drive suspends.
            pass
        await asyncio.to_thread(self.store.dismiss, body)

    async def _advance(self, code: str) -> None:
        raise NotImplementedError

    async def _recover_room(self, code: str) -> None:
        raise NotImplementedError

    async def recover(self) -> int:
        """Warm the cache once at startup without changing a pending phase's deadline."""
        recovered = 0
        for row in await asyncio.to_thread(self.store.list_rooms, states = ("active",)):
            if self.stalls.waiting(row.code):
                continue
            try:
                await deliver(self, row.code, self._recover_room, row.code)
            except (BrokerUnavailable, PlayerError):
                continue
            recovered += 1
        return recovered

    async def _retry(self, code: str) -> None:
        """A durable repair attempt survives both generation changes and process death."""
        row = await asyncio.to_thread(self.store.get, code)
        if row is not None and row.state == "active":
            await asyncio.to_thread(self.store.wake, code, row.revision, self.store.clock() + STALL_RETRY_SECONDS)

    async def _wake(self, code: str, created: float) -> None:
        row = await asyncio.to_thread(self.store.get, code)
        if row is not None and row.created_at == created and row.state == "active":
            await asyncio.to_thread(self.store.wake, code, row.revision, self.store.clock())
            self._schedule_drive(code)


class TableServiceLifecycle(Protocol):
    """Lifecycle hooks a game's live-table service exposes to :class:`TableWorkerProcess`."""

    faults: Faults

    async def recover(self) -> int: ...

    async def rebuild_failures(self) -> list[str]: ...

    async def record_observation(self) -> None: ...

    async def sweep_idle(self, *, idle_ttl_seconds: float) -> int: ...

    async def stop(self) -> None: ...


class TableWorkerProcess:
    """Wraps :class:`Worker` with startup room recovery, observation, and idle room sweeping."""

    def __init__(
        self,
        worker: Worker,
        service: TableServiceLifecycle,
        *,
        idle_ttl_seconds: float,
        sweep_interval_seconds: float,
        label: str = "table",
        logger: logging.Logger | None = None,
        observation_seconds: float = OBSERVATION_SECONDS,
    ) -> None:
        self.worker = worker
        self.service = service
        self.idle_ttl_seconds = float(idle_ttl_seconds)
        self.sweep_interval_seconds = float(sweep_interval_seconds)
        self.label = str(label)
        self.log = log if logger is None else logger
        self.observation_seconds = float(observation_seconds)
        self._tasks: list[asyncio.Task[None]] = []

    @property
    def consumers(self):
        return self.worker.consumers

    async def start(self) -> None:
        await self.worker.start()
        await self.service.record_observation()
        recovered = await self.service.recover()
        if recovered:
            self.log.info("Recovered %d live %s rooms from SQLite on startup.", recovered, self.label)
        self._tasks = [
            asyncio.create_task(self._observation_loop()),
            asyncio.create_task(self._sweep_loop()),
        ]

    async def stop(self) -> None:
        tasks = list(self._tasks)
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions = True)
        await self.worker.stop()
        await self.service.stop()

    async def _observation_loop(self) -> None:
        while True:
            await asyncio.sleep(self.observation_seconds)
            try:
                await self.service.record_observation()
            except Exception:
                self.log.exception("%s table observation failed.", self.label)

    async def _sweep_loop(self) -> None:
        while True:
            await asyncio.sleep(self.sweep_interval_seconds)
            try:
                evicted = await self.service.sweep_idle(idle_ttl_seconds = self.idle_ttl_seconds)
                if evicted:
                    self.log.info("Evicted %d idle %s rooms.", evicted, self.label)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 — record fault and keep sweeping
                self.log.exception("%s idle-room sweep failed.", self.label)
                self.service.faults.record(
                    "tables_sweep_failed",
                    f"{type(error).__name__}: {error}",
                    place = place_of(error),
                )


__all__ = [
    "OBSERVATION_SECONDS",
    "STALLED",
    "STALL_RETRY_SECONDS",
    "Stalling",
    "Stalls",
    "TableHandler",
    "TableServiceLifecycle",
    "TableWorkerProcess",
    "serving",
]
