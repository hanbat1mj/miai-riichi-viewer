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
"""A consumer and the maintenance task that shares its lifetime."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator, Awaitable, Callable

from miai.server.broker.worker import Worker
from miai.server.thread_work import finish_on_cancel


class PoolProcess:
    """Own one maintenance loop beside the shared broker consumer."""

    def __init__(self, worker: Worker, maintenance: Callable[[], Awaitable[None]]) -> None:
        self.worker, self.maintenance, self.consumers = worker, maintenance, worker.consumers
        self.background: asyncio.Task | None = None

    @asynccontextmanager
    async def resources(self) -> AsyncIterator[PoolProcess]:
        """Keep borrowed resources alive through deliveries left by a failed consumer."""
        try:
            yield self
        finally:
            await finish_on_cancel(asyncio.create_task(self.release()))

    async def release(self) -> None:
        await self.stop_maintenance()
        if self.consumers.tasks:
            await asyncio.gather(*self.consumers.tasks, return_exceptions = True)

    async def start(self) -> None:
        await self.worker.start()
        self.background = asyncio.create_task(self.maintenance())
        self.background.add_done_callback(self.maintenance_finished)

    def maintenance_finished(self, task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception() is not None and not self.consumers.failure.done():
            self.consumers.failure.set_result(task.exception())

    async def stop_maintenance(self) -> None:
        if self.background is not None:
            self.background.cancel()
            await asyncio.gather(self.background, return_exceptions = True)

    async def stop(self) -> None:
        await self.stop_maintenance()
        await self.worker.stop()
