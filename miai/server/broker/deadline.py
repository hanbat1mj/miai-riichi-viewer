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
"""Measure a delivery once and leave the response to its process owner."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from contextlib import asynccontextmanager
import time
from typing import Callable

from miai.server.broker.compute_time import ComputeTime, current
from miai.server.broker.events import JobEvents
from miai.server.broker.jobs import JobTable, Stage
from miai.server.broker.schemas import PROBE


class Deadline(ABC):
    @abstractmethod
    def estimate_failed(self, id: str, queue: str) -> None:
        """Handle a failed read of the delivery's updated estimate."""

    @abstractmethod
    def expired(self, queue: str, envelope, stage: Stage | None, fields: dict, elapsed: float,
                budget: float, expected_seconds: float) -> None:
        """Respond once to an overrun while the callback still owns the result."""

    def __init__(self, jobs: JobTable | None, events: JobEvents, *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.jobs, self.events, self.clock = jobs, events, clock

    @asynccontextmanager
    async def computing(self, queue: str, envelope, *, stage: Stage | None, floor: float,
                        fields: dict, expected_seconds: float):
        if stage is not None and self.jobs is None:
            raise TypeError('A durable watchdog requires its job table.')
        compute = ComputeTime(self.clock, self.clock())
        task = asyncio.create_task(self.monitor(queue, envelope, stage = stage,
            floor = floor, fields = fields, compute = compute, expected_seconds = expected_seconds))
        token = current.set(compute)
        try:
            yield
        finally:
            current.reset(token)
            task.cancel()
            await asyncio.gather(task, return_exceptions = True)

    async def monitor(self, queue: str, envelope, *, stage: Stage | None, floor: float, fields: dict,
                      compute: ComputeTime, expected_seconds: float) -> None:
        id = envelope.message_id

        async def refresh() -> None:
            nonlocal expected_seconds
            while True:
                await asyncio.sleep(1.)
                try:
                    row = await asyncio.to_thread(self.jobs.get, id)
                except Exception:
                    self.estimate_failed(id, queue)
                    return
                # After the first external call the displayed ETA includes network
                # time. It must never extend the local computation budget.
                if compute.external:
                    return
                if row is not None and stage.matches(row) and row['state'] == 'queued':
                    expected_seconds = row['expected_seconds']

        reader = asyncio.create_task(refresh()) if stage is not None else None
        try:
            while True:
                await asyncio.sleep(.05)
                budget = max(floor, 4 * expected_seconds)
                elapsed = compute.elapsed()
                if elapsed < budget:
                    continue
                if envelope.kind == PROBE:
                    fields = dict(service = 'broker', job_class = 'queue', message_id = id, queue = queue)
                self.expired(queue, envelope, stage, fields, elapsed, budget, expected_seconds)
                return
        finally:
            if reader is not None:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions = True)
