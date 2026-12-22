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
"""Durable desktop queue records, including work left pending across an update."""

import asyncio
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from miai.riichi.admission import LocalAdmission
from miai.riichi.broker_game import RIICHI
from miai.riichi.broker_reviews import BrokerReviews
from miai.riichi.local.records import LocalSender
from miai.riichi.messages import Kind, PrepareRun, REVIEW_QUEUE, ReviewRun
from miai.riichi.review_store import review_stores
from miai.riichi.worker.process import PoolProcess
from miai.server.broker.events import JobEvents
from miai.server.broker.jobs import JobTable, Stage
from miai.server.broker.local import LocalClient
from miai.server.broker.messages import Message, MessagePriority
from miai.server.broker.schemas import PROBE
from miai.server.broker.topology import Topology
from miai.server.broker.watchdog import Watchdog
from miai.server.broker.worker import PROBE_HANDLER, Consumers, DurableHandler, Worker, decode_body, invoke
from miai.server.database import Database
from miai.server.faults import Faults


@pytest.mark.parametrize("cancel", [False, True])
def test_failed_pool_releases_borrowed_resources_after_the_last_delivery(cancel):
    async def run():
        started, cancelled, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        released = []
        delivery = asyncio.create_task(finish.wait())
        worker = SimpleNamespace(consumers = SimpleNamespace(tasks = {delivery: "work"}),
                                 start = AsyncMock(), stop = AsyncMock())
        failure = ConnectionError("consumer failed")

        async def maintain():
            started.set()
            try:
                await finish.wait()
            finally:
                cancelled.set()

        async def serve():
            try:
                async with PoolProcess(worker, maintain).resources() as process:
                    await process.start()
                    await started.wait()
                    raise failure
            finally:
                released.append(delivery.done() and not delivery.cancelled())

        serving = asyncio.create_task(serve())
        await asyncio.wait_for(cancelled.wait(), 5.)
        assert not serving.done() and not delivery.done()
        if cancel:
            serving.cancel()
            await asyncio.sleep(0)
            serving.cancel()
            await asyncio.sleep(0)
        finish.set()
        with pytest.raises(asyncio.CancelledError if cancel else ConnectionError) as raised:
            await serving
        assert released == [True] and delivery.result()
        if not cancel:
            assert raised.value is failure
        worker.stop.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize("phase", ["warm", "delivery"])
def test_cancellation_keeps_the_worker_until_its_thread_returns(phase):
    async def run():
        loop = asyncio.get_running_loop()
        started, finish = asyncio.Event(), Event()
        order = []

        def read():
            loop.call_soon_threadsafe(started.set)
            assert finish.wait(5.)
            order.append("returned")

        async def deliver():
            try:
                if phase == "warm":
                    await Worker.start(SimpleNamespace(warm_up = read))
                else:
                    await invoke(read, passing = ())
            finally:
                order.append("released")

        delivery = asyncio.create_task(deliver())
        await started.wait()
        delivery.cancel()
        await asyncio.sleep(0)
        delivery.cancel()
        await asyncio.sleep(0)
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await delivery
        assert order == ["returned", "released"]
    asyncio.run(run())


@pytest.mark.parametrize("shared", [False, True])
def test_failed_delivery_during_shutdown_waits_for_other_owned_work(shared):
    async def run():
        entered = [asyncio.Event(), asyncio.Event()]
        cancelled, finish = asyncio.Event(), asyncio.Event()
        events = []
        error = ConnectionError("lost acknowledgement")

        async def handle(queue, index):
            entered[index].set()
            if index == 0:
                await cancelled.wait()
                raise error
            await finish.wait()
            events.append("finished")

        async def cancel():
            events.append("cancel")
            cancelled.set()

        async def close():
            events.append("closed")

        pool = SimpleNamespace(queues = ["work"], shared_slots = shared, slots = 2)
        client = SimpleNamespace(topology = SimpleNamespace(pools = {"pool": pool}))
        consumers = Consumers(client, "pool", "worker", handle)
        consumers.subscriptions.append(SimpleNamespace(name = "work", cancel = cancel, close = close))
        first, second = [asyncio.create_task(consumers._delivery("work", i)) for i in range(2)]
        await asyncio.gather(*(ready.wait() for ready in entered))
        stopping = asyncio.create_task(consumers.stop())
        with pytest.raises(ConnectionError):
            await first
        assert consumers.failure.result() is error
        finish.set()
        await second
        with pytest.raises(ConnectionError) as caught:
            await stopping
        assert caught.value is error
        assert events == ["cancel", "finished", "closed"]
        assert not consumers.tasks and not consumers.subscriptions

    asyncio.run(asyncio.wait_for(run(), 3))


def test_local_pools_keep_distinct_queues_and_cover_every_slot():
    topology = Topology.load()
    pool = topology.pools["review"]
    with pytest.raises(ValueError, match = "nonempty list"):
        replace(pool, queues = [])
    with pytest.raises(ValueError, match = "shared_slots must be a boolean"):
        replace(pool, shared_slots = 1)
    with pytest.raises(ValueError, match = "Prefetch must cover"):
        replace(pool, slots = pool.prefetch + 1)
    with pytest.raises(ValueError, match = "consumes a queue once"):
        replace(pool, queues = [*pool.queues, pool.queues[0]])
    with pytest.raises(ValueError, match = "exactly one pool"):
        replace(topology, pools = {name: value for name, value in topology.pools.items() if name != "review"})


@pytest.fixture
def deliveries(tmp_path):
    from miai.server.broker import outbox
    path = tmp_path / 'library.sqlite'
    topology = Topology.load()
    sender = LocalSender()
    faults = Faults(None, service = 'riichi', request_log = sender)
    schemas = RIICHI.schemas
    events = JobEvents(sender, faults, topology, classifiers = {'riichi': RIICHI.classify}, schemas = schemas)
    queue = 'riichi.prepare.v4'
    request_id = '1800000000.123-' + 'a' * 32
    request = ReviewRun(log = {'name': ['東', '南', '西']}, seat = 0, mode = 'first', client = None,
                        source = 'pasted', miai_seats = [])
    body = PrepareRun(target = REVIEW_QUEUE, request = request)

    def opened(jobs):
        return LocalClient(jobs.database, topology, events = events, schemas = schemas)

    def stage(jobs, id, priority = MessagePriority.NORMAL):
        message = Message(id, request_id, 1., Kind.PREPARE, body, schemas = schemas)
        with jobs.database.write_transaction() as conn:
            assert jobs.admit_in(conn, id, queue, message.kind, accepted_at = 1., final_destination = REVIEW_QUEUE,
                                 capacity = 8, mode = request.mode, source = request.source, client = request.client,
                                 seat = request.seat, events = None, expected_seconds = 1.)
            return jobs.enqueue_in(conn, 'analysis', queue, message, priority)

    return SimpleNamespace(opened = opened, stage = stage, path = path, queue = queue,
                           request_id = request_id, schemas = schemas, body = body, outbox = outbox)


def test_slow_probe_reports_once_and_keeps_the_callback_alive():
    async def run():
        now, events = [0.], Mock()
        timer = Watchdog(None, events, clock = lambda: now[0])
        probe = SimpleNamespace(message_id = 'probe', kind = PROBE)
        async with asyncio.timeout(3), timer.computing('queue', probe, stage = None,
                floor = 2., fields = {}, expected_seconds = 0.):
            now[0] = 2.
            while not events.record.called:
                await asyncio.sleep(.01)
            await asyncio.sleep(.1)
        events.record.assert_called_once_with(event = 'watchdog', job_id = 'probe', compute_s = 2.,
            budget_s = 2., expected_s = 0., service = 'broker', job_class = 'queue', message_id = 'probe', queue = 'queue')
    asyncio.run(run())


def test_failed_estimate_read_keeps_the_last_watchdog_budget(deliveries, caplog):
    async def run():
        now = [0.]
        jobs = Mock()
        jobs.get.side_effect = sqlite3.OperationalError('estimate unavailable')
        events = Mock()
        message = Message('one', deliveries.request_id, 1., Kind.PREPARE, deliveries.body, schemas = deliveries.schemas)
        timer = Watchdog(jobs, events, clock = lambda: now[0])
        stage = Stage(deliveries.queue, Kind.PREPARE)
        async with asyncio.timeout(5), timer.computing(deliveries.queue, message, stage = stage,
                floor = 3., fields = dict(stage = 'prepare'), expected_seconds = 2.):
            while 'estimate read failed' not in caplog.text:
                await asyncio.sleep(.01)
            assert 'estimate unavailable' in caplog.text
            now[0] = 8.
            while not events.record.called:
                await asyncio.sleep(.01)
            assert events.record.call_args.kwargs['budget_s'] == 8.
            assert events.record.call_args.kwargs['event'] == 'watchdog'

    asyncio.run(run())


def test_progress_reads_the_job_and_its_place_from_one_snapshot(deliveries, monkeypatch):
    with closing(JobTable(deliveries.path)) as reader, closing(JobTable(deliveries.path)) as writer:
        stores = review_stores(dict(review_dir = deliveries.path.parent / 'reviews', review_keep_days = 30))
        desk = BrokerReviews(reader, deliveries.opened(reader), stores, schemas = deliveries.schemas,
                             admission = LocalAdmission())
        first, second = 'a' * 20, 'b' * 20
        for at, id in enumerate((first, second), 1):
            assert writer.admit(id, deliveries.queue, Kind.PREPARE, accepted_at = at, final_destination = REVIEW_QUEUE,
                                capacity = 8, mode = 'first', source = 'pasted', client = None, seat = 0,
                                events = None, expected_seconds = 1.)

        def finish_both(target):
            # No committed state has the second job queued alone.
            for id in (second, first):
                assert writer.failed(id, now = 3., error = 'failed')
            return JobTable.ahead_condition(target)

        monkeypatch.setattr(reader, 'ahead_condition', finish_both)
        assert desk.progress(second, now = 3.) == dict(id = second, status = 'queued', ahead = 1, elapsed = 1., estimate = 2.)
        assert desk.progress(second, now = 4.) == dict(id = second, status = 'failed', error = 'failed')


def test_pending_steps_keep_their_priority_order_and_attempt_across_restarts(deliveries, monkeypatch):
    case = deliveries
    path, queue, body = case.path, case.queue, case.body
    request_id, schemas = case.request_id, case.schemas
    steps = {'old': 7}
    monkeypatch.setattr(case.outbox, 'time', SimpleNamespace(time = lambda: 1800000000.123456))

    async def run():
        with closing(JobTable(path)) as jobs:
            client = case.opened(jobs)
            db = jobs.database
            # The previous desktop stored this row, took it twice, then exited before acknowledgement.
            fields = dict(request_id = request_id, enqueued_at_us = 1800000000123456, kind = 'analysis.prepare',
                          schema = 1, job_step = 7)
            with db.write_transaction() as conn:
                conn.execute("""INSERT INTO local_deliveries (queue, message_id, headers, body, priority, deliveries)
                    VALUES (?, ?, ?, ?, 0, 2)""", (queue, 'old', json.dumps(fields), body.model_dump_json().encode()))
            for id, priority in (('first', MessagePriority.HIGH), ('second', MessagePriority.HIGH),
                                 ('last', MessagePriority.NORMAL)):
                steps[id] = case.stage(jobs, id, priority)
                assert await jobs.outbox.dispatch(client, steps[id])
            first = client.take(queue)
            assert first.message_id == 'first' and first.attempt == 0
            # Simulate an exit without acknowledgement. No in-memory notice remains on reopen.
        with closing(JobTable(path)) as jobs:
            client = case.opened(jobs)
            again = client.take(queue)
            assert again.message_id == 'first' and again.attempt == 1
            await again.requeue()
            for id, attempt in (('first', 2), ('second', 0), ('old', 2), ('last', 0)):
                delivery = client.take(queue)
                envelope = delivery.envelope(schemas = schemas)
                assert envelope.message_id == id and envelope.request_id == request_id
                assert envelope.enqueued_at == 1800000000.123456
                assert delivery.attempt == attempt
                assert delivery.job_step == steps[id]
                assert decode_body(envelope, delivery.body, schemas = schemas).body == body
                await delivery.ack()
            assert client.take(queue) is None

    asyncio.run(run())


def test_superseded_step_skips_a_broken_body_and_preserves_its_successor(deliveries):
    async def run():
        with closing(JobTable(deliveries.path)) as jobs:
            client = deliveries.opened(jobs)
            queue = deliveries.queue
            first = deliveries.stage(jobs, 'one')
            assert await jobs.outbox.dispatch(client, first)
            stale = client.take(queue)
            stale.body = b'{'
            stage = Stage(queue, Kind.PREPARE)
            message = Message('one', deliveries.request_id, 1., Kind.PREPARE, deliveries.body, schemas = deliveries.schemas)
            second = jobs.transfer('analysis', stage, first, stage, message, MessagePriority.NORMAL)
            assert second is not None and await jobs.outbox.dispatch(client, second)

            handlers = {name: {PROBE: PROBE_HANDLER} for name in client.topology.pools['prepare'].queues}
            handlers[queue][Kind.PREPARE] = DurableHandler(Mock(), Mock(), Mock(), Mock())
            worker = Worker(client, 'prepare', 'local', jobs = jobs, faults = client.events.faults, handlers = handlers,
                            schemas = deliveries.schemas, warm_up = Mock(), identity = 'local', state = {})
            await worker._delivery(queue, stale)
            assert stale.settled and jobs.expects('one', queue, Kind.PREPARE, second)
            assert client.take(queue).job_step == second

    asyncio.run(run())


def test_local_confirmation_and_delivery_rollback_and_recover_together(deliveries, monkeypatch):
    async def run():
        with closing(JobTable(deliveries.path)) as jobs:
            client = deliveries.opened(jobs)
            step = deliveries.stage(jobs, 'one')
            confirm = jobs.outbox.confirmed_in

            def fail(conn, row):
                confirm(conn, row)
                assert conn.execute('SELECT count(*) FROM local_deliveries').fetchone()[0] == 1
                assert conn.execute('SELECT published FROM jobs').fetchone()[0] == 1
                raise OSError('commit interrupted')

            monkeypatch.setattr(jobs.outbox, 'confirmed_in', fail)
            with pytest.raises(OSError, match = 'commit interrupted'):
                await jobs.outbox.dispatch(client, step)
        with closing(JobTable(deliveries.path)) as jobs:
            client = deliveries.opened(jobs)
            assert jobs.get('one')['published'] == 0
            assert client.take(deliveries.queue) is None
            assert jobs.outbox.first('analysis', deliveries.queue) == step
            assert all(await asyncio.gather(*(jobs.outbox.dispatch(client, step) for _ in range(2))))
            assert jobs.get('one')['published'] == 1
            assert jobs.outbox.load(step) is None
            incoming = client.take(deliveries.queue)
            assert incoming.message_id == 'one' and incoming.job_step == step
            await incoming.ack()
            assert client.take(deliveries.queue) is None
    asyncio.run(run())


def test_cancelling_the_sender_does_not_strand_a_committed_delivery(deliveries, monkeypatch):
    async def run():
        with closing(JobTable(deliveries.path)) as jobs:
            client = deliveries.opened(jobs)
            step = deliveries.stage(jobs, 'one')
            confirm = jobs.outbox.confirmed_in
            loop, reached, resume = asyncio.get_running_loop(), asyncio.Event(), Event()

            def pause(conn, row):
                loop.call_soon_threadsafe(reached.set)
                assert resume.wait(5)
                confirm(conn, row)

            monkeypatch.setattr(jobs.outbox, 'confirmed_in', pause)
            pending = asyncio.create_task(jobs.outbox.dispatch(client, step))
            try:
                await asyncio.wait_for(reached.wait(), 3)
                pending.cancel()
                retry = asyncio.create_task(jobs.outbox.dispatch(client, step))
                await asyncio.sleep(0)
                assert not client.wake[deliveries.queue].is_set()
            finally:
                resume.set()
            with pytest.raises(asyncio.CancelledError):
                await pending
            assert await retry
            assert client.wake[deliveries.queue].is_set()
            assert jobs.outbox.load(step) is None
            incoming = client.take(deliveries.queue)
            assert incoming.job_step == step
            await incoming.ack()
            assert client.take(deliveries.queue) is None
    asyncio.run(run())


def test_local_workers_share_an_operation_lock_across_database_handles(tmp_path):
    async def run():
        path = tmp_path / "game.sqlite"
        with closing(Database(path)) as owner, closing(Database(path)) as retry:
            waiting = asyncio.Event()
            entered = asyncio.Event()

            async def redeliver():
                waiting.set()
                async with retry.exclusive("move"):
                    entered.set()

            async with owner.exclusive("move"):
                task = asyncio.create_task(redeliver())
                await waiting.wait()
                async with retry.exclusive("different"):
                    with retry.write_transaction() as conn:
                        assert conn.in_transaction
                    assert not entered.is_set()
            await task
            assert entered.is_set()
            assert not path.with_name(path.name + ".operations.lock").exists()
    asyncio.run(run())
