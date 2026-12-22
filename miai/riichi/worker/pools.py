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
"""Shared review, editor and preparation pools for local and hosted games."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack, asynccontextmanager
from dataclasses import dataclass
from functools import partial
import logging
import os
import time
from typing import TYPE_CHECKING, AsyncIterator, Callable

from miai.riichi.review_store import ReviewStore, review_archive
from miai.riichi.worker.process import PoolProcess
from miai.server.broker.client import Transport
from miai.server.broker.runtime import Runtime
from miai.server.broker.worker import Worker
from miai.server.faults import place_of

if TYPE_CHECKING:
    from miai.riichi.prepare_inputs import PrepareInputs
    from miai.riichi.worker.prepared_store import PreparedStore
    from miai.server.broker.jobs import JobTable
    from miai.server.broker.schemas import Schemas

SWEEP_INTERVAL_SECONDS = 6 * 3600

EDIT = "riichi.prepared.edit.v4"


@dataclass(frozen = True)
class ReviewModel:
    hashes: dict[str, dict[str, str]]
    library: object
    reviewer: Callable
    forward: Callable
    simulator: Callable
    warm_up: Callable[[], None]
    close: Callable[[], None]


def assemble_review_model(models: dict, stack: ExitStack) -> ReviewModel:
    from riichi_runtime.game.review import review, review_prepared
    from miai.riichi.pool_descriptor import model_hashes
    from miai.riichi.worker.branches import Simulator
    from miai.riichi.worker.warmup import warm_up

    return ReviewModel(model_hashes(models), next(iter(models.values())).library,
        lambda played, seat, bot: review(played, seat, models[len(played.names), bot], bot = bot),
        lambda prepared, *, map_hands: review_prepared(prepared, models[prepared.players, prepared.bot], map_hands = map_hands),
        Simulator(models), partial(warm_up, models), stack.pop_all().close)


def preparation_stores(archive: ReviewStore, jobs: JobTable, schemas: Schemas) -> tuple[PreparedStore, PrepareInputs]:
    from miai.riichi.artifact_contract import frame_contracts
    from miai.riichi.prepare_inputs import PrepareInputs
    from miai.riichi.worker.prepared_store import PreparedStore

    frames = PreparedStore(archive, jobs, identities = frame_contracts())
    return frames, PrepareInputs(archive, jobs, schemas = schemas)


@asynccontextmanager
async def analysis_pool(runtime: Runtime, client: Transport, worker_id: str, *, pool_name: str,
                        model: ReviewModel, warm_up: Callable[[Callable], None] | None, make_handlers: Callable) -> AsyncIterator[PoolProcess]:
    """Borrow the model until consumers drain. A shared process warms it once across its pools."""
    from riichi_runtime.game.mjai_history import OwnDraws
    from riichi_runtime.game.review import review_workers
    from miai.riichi.artifact_contract import contract_fields, pool_identity
    from miai.riichi.pool_descriptor import stage_models

    game = runtime.games["riichi"]
    config, pool = game.settings, runtime.topology.pools[pool_name]
    with review_workers(pool.threads) as map_hands:
        store = review_archive(config)
        frames, inputs = preparation_stores(store, game.jobs, runtime.schemas)
        handlers = make_handlers(models = stage_models(game.jobs, model.hashes), library = model.library,
            forward = partial(model.forward, map_hands = map_hands),
            reviewer = model.reviewer, simulator = model.simulator, store = store, jobs = game.jobs,
            faults = game.faults, state = {}, frames = frames, inputs = inputs)
        if pool_name == "edit":
            handlers.state['history_belief'] = OwnDraws.name
            queues, callbacks = {EDIT: handlers.state}, {EDIT: handlers.edit_handlers()}
        else:
            queues, callbacks = handlers.review_state(), handlers.review_handlers()
        state = dict(contract_fields(frames.identities), pid = os.getpid(), models = model.hashes, queues = queues)
        def warmed() -> None:
            if warm_up is not None:
                warm_up(map_hands)
            store.repair(game.jobs, pool.queues)
        worker = Worker(client, pool_name, worker_id, jobs = game.jobs, faults = game.faults,
            handlers = callbacks, warm_up = warmed, identity = pool_identity(model.hashes), state = state, schemas = runtime.schemas)
        async with PoolProcess(worker, partial(sweep_forever, store, game.jobs, game.faults)).resources() as process:
            yield process


async def sweep_forever(store: ReviewStore, jobs, faults) -> None:
    from miai.server.thread_work import run_threaded

    while True:
        try:
            gone = await run_threaded(partial(store.sweep, jobs, now = time.time()))
        except Exception as error:  # noqa: BLE001 - retain scheduled expiry after a recorded failure
            logging.exception("The reviews' sweep failed")
            faults.record("reviews_sweep_failed", f"{type(error).__name__}: {error}", place = place_of(error))
        else:
            if gone:
                logging.info("Swept %d old reviews.", gone)
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


@asynccontextmanager
async def preparation_pool(runtime: Runtime, client: Transport, worker_id: str, *, make_handlers: Callable) -> AsyncIterator[Worker]:
    from riichi_runtime.game.review import prepare_review
    from miai.riichi.worker.warmup import samples
    from miai.riichi.pool_descriptor import prepare_descriptor
    from miai.riichi.model_packages import library_path

    game = runtime.games['riichi']
    config = game.settings
    descriptor = prepare_descriptor(runtime.topology)
    archive = review_archive(config)
    from mikiri import MikiriLibrary
    library = MikiriLibrary(library_path(config))
    frames, inputs = preparation_stores(archive, game.jobs, runtime.schemas)
    handlers = make_handlers(library = library, frames = frames, inputs = inputs, faults = game.faults)
    def warm() -> None:
        for players, parsed in samples(first_hand = True):
            prepare_review(parsed, 0, library = library, bot = library.bots(players)[0])
        frames.sweep()
        inputs.sweep()
    yield Worker(client, 'prepare', worker_id, jobs = game.jobs, faults = game.faults,
        handlers = handlers.handlers(), warm_up = warm, identity = descriptor['identity'],
        state = dict(descriptor['state'], pid = os.getpid(), prepare = handlers.state), schemas = runtime.schemas)
