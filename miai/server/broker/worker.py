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
"""One bounded consume mechanism; pools inject their own deterministic handlers."""

from __future__ import annotations

import asyncio
import base64
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from functools import partial
import inspect
from typing import ContextManager
import sqlite3
import time
from typing import Awaitable, Callable, Protocol, TypeVar

from miai.server.broker.client import BrokerUnavailable, Incoming, Subscription, Transport
from miai.server.broker.commands import CommandError, Commands
from miai.server.broker.jobs import Claim, JobTable, Stage
from miai.server.broker.limits import QueueFull
from miai.server.broker.messages import Envelope, JobMessage, Message, MessagePriority
from miai.server.broker.schemas import PROBE, Schemas
from miai.server.broker.watchdog import Watchdog
from miai.server.errors import PlayerError
from miai.server.faults import Faults, place_here, place_of
from miai.server.thread_work import finish_on_cancel, run_threaded


@dataclass(frozen = True)
class Forwarded:
    """The next delivery supplies the outcome under this command's identity."""

    queue: str
    reason: str


@dataclass(frozen = True)
class Transfer:
    destination: Stage
    message: Message
    reason: str


@dataclass(frozen = True)
class StoredTransfer:
    """Verified stage output. Rebuild the next message only when the stage gets its turn."""
    restore: Callable[[], Transfer]


@dataclass(frozen = True)
class Completed:
    answer: dict
    won: bool


@dataclass(frozen = True)
class EventHandler:
    run: Callable[[Message, str], dict | Forwarded | Awaitable[dict | Forwarded]]


@dataclass(frozen = True)
class CommandHandler(EventHandler):
    commands: Commands

    def operation_key(self, message: Message) -> str:
        return message.message_id


@dataclass(frozen = True)
class ForwardingHandler(CommandHandler):
    """Pass the same command to another queue without completing its caller's receipt."""

    producer: str

    @staticmethod
    def step(queue: str, message: Message) -> str:
        return f"forward:{queue}:{message.message_id}"

    def forward(self, source: str, answer: Forwarded, message: Message, priority: MessagePriority) -> int:
        # The source owns the command lock through this commit. The step survives
        # confirmation, when the outbox row is gone and the answer may still be pending.
        with self.commands.db.write_transaction() as conn:
            self.commands.finish_in(conn, self.step(source, message), dict(destination = answer.queue, reason = answer.reason))
            return self.commands.outbox.stage_in(conn, self.producer, answer.queue, message, priority = priority, due_at = 0.)


@dataclass(frozen = True)
class CallbackHandler(CommandHandler):
    """Commit an outcome and the next durable message in a single transaction."""

    finish: Callable[[Message, dict, float | None], int | None]


@dataclass(frozen = True)
class WakeupHandler(CommandHandler):
    """A notice has no caller to accept a refusal. Keep its continuation until consumed."""

    renew: Callable[[Message, bool], int | None]


@dataclass(frozen = True)
class RoomHandler(CommandHandler):
    """Room wakeups invite a fresh read of an already committed projection."""

    notify: Callable[[Message, dict], Awaitable[None]]
    invalid_move: Callable[[str], Awaitable[None]]


@dataclass(frozen = True)
class RowHandler:
    """Handler backed by its own SQLite row outside ``JobTable``; settles that row on delivery-limit or bug failure."""

    run: Callable[[Message, str], dict | Forwarded | Awaitable[dict | Forwarded]]
    exhausted: Callable[[Message, str], None | Awaitable[None]]


@dataclass(frozen = True)
class DurableHandler:
    run: Callable[[Message, str], dict]
    evidence: Callable[[Message], dict]
    locked: Callable[[], ContextManager]
    stored_output: Callable[[Message], Completed | None]


@dataclass(frozen = True)
class StagedHandler:
    run: Callable[[Message, str], dict | Transfer]
    evidence: Callable[[Message], dict]
    locked: Callable[[], ContextManager]
    stored_output: Callable[[Message], Completed | StoredTransfer | None]
    destinations: tuple[Stage, ...]
    cleanup: Callable[[str], None]


Handler = EventHandler | RowHandler | DurableHandler | StagedHandler


def has_job_row(handler: Handler) -> bool:
    return isinstance(handler, (DurableHandler, StagedHandler))


def body_evidence(message: Message) -> dict:
    return message.body.model_dump()


def probe(message: Message, id: str) -> dict:
    return dict(ok = True)


PROBE_HANDLER = EventHandler(probe)
DeliveryHandler = Callable[[str, Incoming], Awaitable[None]]
T = TypeVar('T')


class HandlerFailure(Exception):
    """Only a compute callback's exception. Infrastructure errors pass through."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        super().__init__(str(error))


INFRASTRUCTURE = (sqlite3.Error, OSError, BrokerUnavailable, QueueFull)
STORAGE_ERRORS = (sqlite3.OperationalError, OSError)


async def invoke(callback: Callable[..., T | Awaitable[T]], *arguments, passing: tuple[type[Exception], ...]) -> T:
    try:
        if inspect.iscoroutinefunction(callback):
            return await callback(*arguments)
        return await run_threaded(callback, *arguments)
    except passing:
        raise
    except Exception as error:
        raise HandlerFailure(error) from error


class Consumers:
    """Per-queue channels, prefetch/slots, cancel-before-drain and task ownership."""

    def __init__(self, client: Transport, pool: str, worker: str, handler: DeliveryHandler) -> None:
        self.client, self.pool, self.worker, self.handler = client, pool, worker, handler
        self.settings = client.topology.pools[pool]
        self.subscriptions: list[Subscription] = []
        self.tasks: dict[asyncio.Task, str] = {}
        self.failure: asyncio.Future[Exception] = asyncio.get_running_loop().create_future()
        if self.settings.shared_slots:
            shared = asyncio.Semaphore(self.settings.slots)
            self.sources = {queue: (queue, shared) for queue in self.settings.queues}
        else:
            self.sources = {queue: (queue, asyncio.Semaphore(self.settings.slots)) for queue in self.settings.queues}

    @property
    def tag(self) -> str:
        return f"{self.pool}:{self.worker}"

    async def start(self) -> None:
        if self.subscriptions:
            raise RuntimeError("A pool's consumers may be opened once.")
        for name in self.settings.queues:
            await self._subscribe(name)

    async def subscribe_separately(self, queue: str, source: str) -> None:
        """Drain an independent source through the same handlers and failure monitor."""
        self.sources[source] = (queue, asyncio.Semaphore(self.settings.slots))
        await self._subscribe(source)

    async def _subscribe(self, source: str) -> None:
        subscription = await self.client.subscribe(source, partial(self._delivery, source),
            prefetch = self.settings.prefetch, tag = self.tag, failure = self.failure)
        self.subscriptions.append(subscription)

    async def _delivery(self, source: str, incoming: Incoming) -> None:
        queue, slots = self.sources[source]
        task = asyncio.current_task()
        self.tasks[task] = source
        try:
            async with slots:
                await self.handler(queue, incoming)
        except Exception as error:
            if not self.failure.done():
                self.failure.set_result(error)
            raise
        finally:
            self.tasks.pop(task)

    async def stop(self) -> None:
        # Cancelling a gather would cancel the deliveries that still own their channels.
        await finish_on_cancel(asyncio.create_task(self.drain()))

    async def drain(self) -> None:
        # One failed acknowledgement must not close another delivery's channel.
        outcomes = []
        for queue in reversed(self.subscriptions):
            await queue.cancel()
            if not self.settings.shared_slots:
                owned = [task for task, name in self.tasks.items() if name == queue.name]
                if owned:
                    outcomes.extend(await asyncio.gather(*owned, return_exceptions = True))
        if self.tasks:
            outcomes.extend(await asyncio.gather(*self.tasks, return_exceptions = True))
        for queue in self.subscriptions:
            await queue.close()
        self.subscriptions.clear()
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome


def decode_body(envelope: Envelope, body: bytes, *, schemas: Schemas) -> Message:
    payload = schemas.definition(envelope.kind).model.model_validate_json(body)
    return Message(envelope.message_id, envelope.request_id, envelope.enqueued_at, envelope.kind, payload, schemas = schemas)


@dataclass
class Delivery:
    queue: str
    incoming: Incoming
    envelope: Envelope
    handler: Handler
    attempt: int
    row: dict | None
    message: Envelope | Message
    began: float
    queue_seconds: float
    fields: dict = field(default_factory = dict)
    decision: Claim | None = None
    handler_seconds: float | None = None
    locks: AsyncExitStack = field(default_factory = AsyncExitStack)

    def evidence(self) -> dict:
        return dict(queue = self.queue, message_id = self.envelope.message_id,
                    body_base64 = base64.b64encode(self.incoming.body).decode())


class Worker:
    def __init__(self, client: Transport, pool: str, worker: str, *, jobs: JobTable | None, faults: Faults,
                 handlers: dict[str, dict[str, Handler]], schemas: Schemas, warm_up: Callable[[], None], identity: str, state: dict,
                 clock: Callable[[], float] = time.time) -> None:
        settings = client.topology.pools[pool]
        if set(handlers) != set(settings.queues):
            raise ValueError('Handlers must cover exactly the configured pool queues.')
        if any(PROBE not in registered for registered in handlers.values()):
            raise ValueError('Every compute queue must handle the same capacity probe.')
        if jobs is None and any(has_job_row(handler) for registered in handlers.values() for handler in registered.values()):
            raise ValueError('Durable handlers require an explicit job table.')
        self.client, self.pool, self.worker, self.jobs, self.faults = client, pool, worker, jobs, faults
        self.clock, self.events, self.schemas = clock, client.events, schemas
        self.handlers, self.warm_up, self.identity, self.state = handlers, warm_up, identity, state
        self.consumers = Consumers(client, pool, worker, self._delivery)
        self.watchdog = Watchdog(jobs, self.events)
        self.dispatchers = {}
        for registered in handlers.values():
            for handler in registered.values():
                if isinstance(handler, (RoomHandler, WakeupHandler)):
                    self.dispatchers['table'] = handler.commands.outbox
                elif isinstance(handler, CallbackHandler):
                    self.dispatchers['seat'] = handler.commands.outbox
                elif isinstance(handler, ForwardingHandler):
                    self.dispatchers[handler.producer] = handler.commands.outbox
                elif has_job_row(handler):
                    self.dispatchers[pool] = jobs.outbox
        self.senders: list[asyncio.Task] = []

    def sender_completed(self, sender: asyncio.Task) -> None:
        if not sender.cancelled() and sender.exception() is not None and not self.consumers.failure.done():
            self.consumers.failure.set_result(sender.exception())

    async def start(self) -> None:
        await run_threaded(self.warm_up)
        if self.jobs is not None:
            self.jobs.register_pool(self.pool, self.worker, self.identity, started_at = self.clock(), state = self.snapshot())
        await self.consumers.start()
        for producer, outbox in self.dispatchers.items():
            sender = asyncio.create_task(outbox.run(self.client, producer))
            sender.add_done_callback(self.sender_completed)
            self.senders.append(sender)

    def snapshot(self) -> dict:
        return dict(self.state, **self.faults.snapshot())

    def record_state(self) -> None:
        if self.jobs is None:
            raise TypeError('Recording durable pool state requires a job table.')
        if not self.jobs.pool_state(self.pool, self.worker, self.snapshot()):
            raise RuntimeError('A registered worker has no pool row.')

    async def reject_invalid(self, queue: str, incoming: Incoming) -> None:
        # An unreadable command can still name an authenticated move. Only its
        # room store can match it and let the player retry the same decision.
        if incoming.message_id is not None:
            for handler in self.handlers[queue].values():
                if isinstance(handler, RoomHandler):
                    try:
                        await handler.invalid_move(incoming.message_id)
                    except (BrokerUnavailable, QueueFull, *STORAGE_ERRORS):
                        await self.requeue(incoming)
                        return
        await incoming.reject()

    async def decode(self, queue: str, incoming: Incoming) -> Delivery | None:
        try:
            envelope = incoming.envelope(schemas = self.schemas)
            handler = self.handlers[queue][envelope.kind]
            if has_job_row(handler) and type(incoming.job_step) is not int:
                raise ValueError('A job delivery requires its committed step number.')
            attempt = incoming.attempt
            if type(attempt) is not int or attempt < 0:
                raise ValueError('The broker delivery count must be nonnegative.')
        except (ValueError, KeyError, TypeError) as error:
            self.events.faults.record('broker_message_invalid', str(error), evidence = dict(
                message_id = incoming.message_id, queue = queue, body_base64 = base64.b64encode(incoming.body).decode()), place = place_of(error))
            if self.jobs is not None:
                self.record_state()
            await self.reject_invalid(queue, incoming)
            return None
        row = await asyncio.to_thread(self.jobs.get, envelope.message_id) if has_job_row(handler) else None
        delivery = Delivery(queue, incoming, envelope, handler, attempt, row, envelope,
                            time.monotonic(), max(0., self.clock() - envelope.enqueued_at))
        if has_job_row(handler) and row is None:
            self.events.faults.record('broker_job_missing', 'Durable broker work has no job row.', evidence = delivery.evidence(), place = place_here())
            self.record_state()
            await incoming.reject()
            return None
        return delivery

    def current_step(self, delivery: Delivery) -> bool:
        return self.jobs.expects(delivery.envelope.message_id, delivery.queue, delivery.envelope.kind,
                                 delivery.incoming.job_step)

    async def _delivery(self, queue: str, incoming: Incoming) -> None:
        delivery = await self.decode(queue, incoming)
        if delivery is None:
            return
        handler = delivery.handler
        async with delivery.locks:
            if has_job_row(handler):
                await delivery.locks.enter_async_context(self.jobs.database.exclusive(f"job:{queue}:{delivery.envelope.message_id}"))
                if not await asyncio.to_thread(self.current_step, delivery):
                    await incoming.ack()
                    return
            try:
                message = decode_body(delivery.envelope, incoming.body, schemas = self.schemas)
                delivery.message = (JobMessage.at_step(message, incoming.job_step, schemas = self.schemas)
                                    if has_job_row(handler) else message)
            except (ValueError, KeyError, TypeError) as error:
                await self.settle_invalid(delivery, error)
                return
            if not isinstance(handler, CommandHandler):
                await self.process(delivery)
                return
            try:
                # Check the receipt inside the operation lock. A seat can have many distinct commands.
                await delivery.locks.enter_async_context(handler.commands.db.exclusive(handler.operation_key(delivery.message)))
                if isinstance(handler, ForwardingHandler):
                    step = handler.step(queue, delivery.message)
                    if await asyncio.to_thread(handler.commands.result, step) is not None:
                        # Even at the wire limit, only the destination can answer now.
                        await incoming.ack()
                        return
                await self.process(delivery)
            except STORAGE_ERRORS as error:
                # A write may have committed before a later read or notification failed.
                # Redelivery rechecks the receipt before applying any mutation.
                await delivery.locks.aclose()
                self.faults.record(self.client.topology.queues[queue].fault_code, f"{type(error).__name__}: {error}",
                    job_id = delivery.message.message_id, evidence = delivery.evidence(), place = place_of(error))
                await self.requeue(delivery.incoming)

    @staticmethod
    async def requeue(incoming: Incoming) -> None:
        # A full destination can otherwise spend the entire wire delivery budget
        # in a tight loop before a single slot has had time to become available.
        await asyncio.sleep(.5)
        await incoming.requeue()

    async def process(self, delivery: Delivery) -> None:
        queue = delivery.queue
        settings = self.client.topology.queues[queue]
        try:
            delivery.fields = {} if delivery.message.kind == PROBE else self.events.message_fields(queue, delivery.message)
            async with self.watchdog.computing(queue, delivery.message, fields = delivery.fields,
                    stage = None if delivery.row is None else Stage(delivery.row['queue'], delivery.row['kind']),
                    floor = settings.watchdog_floor,
                    expected_seconds = 0. if delivery.row is None else delivery.row['expected_seconds']):
                answer = await self.claim(delivery)
                if delivery.message.kind != PROBE and delivery.attempt:
                    self.events.record(event = 'redelivered', job_id = delivery.message.message_id,
                        attempt = delivery.attempt, **delivery.fields)
        except (BrokerUnavailable, QueueFull):
            await self.requeue(delivery.incoming)
            return
        except (HandlerFailure, ValueError, KeyError, TypeError) as failure:
            await self.settle_failure(delivery, failure.error if isinstance(failure, HandlerFailure) else failure)
        else:
            await self.settle(delivery, answer)

    def claim_record(self, delivery: Delivery) -> tuple[Claim, Completed | Transfer | None, dict | None]:
        message, handler = delivery.message, delivery.handler
        if not isinstance(handler, (DurableHandler, StagedHandler)):
            raise TypeError('Claiming a job row requires a durable or staged handler.')
        settings = self.client.topology.queues[delivery.queue]
        stage = Stage(delivery.queue, message.kind)
        # Reconstructing a stored transfer can itself replay the complete input.
        with self.jobs.database.read_transaction() as database:
            claim = self.jobs.recovery_in(database, message.message_id, stage, delivery.incoming.job_step)
        if claim.action == 'ACK':
            return claim, None, None
        defer = claim.action == 'DEFER'
        stored = None
        # A replacement delivery starts with a fresh wire count. At the limit, only
        # a verified artifact can wait for reconstruction. A miss must fail now.
        if not defer or delivery.attempt >= settings.wire_limit:
            stored = handler.stored_output(message)
            defer = defer and isinstance(stored, StoredTransfer)
        evidence = None
        with handler.locked():
            if not self.current_step(delivery):
                return Claim('ACK', self.jobs.get(message.message_id)), None, None
            if not defer:
                claim = self.jobs.claim(message.message_id, self.worker, now = self.clock(), output = stored is not None,
                    attempt = delivery.attempt, application_limit = settings.application_limit,
                    wire_limit = settings.wire_limit, error = settings.fault_code)
            if claim.action == 'DEFER':
                # A foreground job arrived after publication. Commit a new step before ACKing the
                # old one, leaving the runner free and preserving the stage's failure count.
                self.jobs.transfer(self.pool, stage, delivery.incoming.job_step, stage,
                                   message, delivery.incoming.priority)
                return Claim('ACK', claim.row), None, None
            if claim.action == 'FAIL':
                evidence = dict(delivery.evidence(), stage_failures = claim.row['stage_failures'],
                    attempt = delivery.attempt, input = handler.evidence(message))
            if isinstance(handler, StagedHandler) and claim.row is not None and claim.row['state'] in ('done', 'failed'):
                handler.cleanup(message.message_id)
        # The archive lookup can race admission. Reconstruct only after winning
        # the claim, outside both the archive lock and the database transaction.
        if isinstance(stored, StoredTransfer):
            return claim, stored.restore() if claim.action == 'ADVANCE' else None, evidence
        return claim, stored, evidence

    async def claim(self, delivery: Delivery) -> dict | Transfer | Forwarded:
        settings = self.client.topology.queues[delivery.queue]
        if isinstance(delivery.handler, CommandHandler):
            answer = await asyncio.to_thread(delivery.handler.commands.result, delivery.message.message_id)
            if answer is not None:
                return answer
        if not has_job_row(delivery.handler):
            if delivery.attempt >= settings.wire_limit:
                if isinstance(delivery.handler, RowHandler):
                    await invoke(delivery.handler.exhausted, delivery.message, delivery.message.message_id,
                                 passing = INFRASTRUCTURE)
                self.faults.record(settings.fault_code, 'Command delivery attempt limit reached.',
                                   job_id = delivery.envelope.message_id, evidence = delivery.evidence(), place = place_here())
                return dict(failure = dict(code = settings.fault_code))
            return await self.execute(delivery)
        decision, output, evidence = await invoke(self.claim_record, delivery, passing = INFRASTRUCTURE)
        delivery.decision, delivery.row = decision, decision.row
        if evidence is not None:
            fault = await asyncio.to_thread(self.faults.record, settings.fault_code,
                'Delivery attempt limit reached.', job_id = delivery.message.message_id, evidence = evidence, place = place_here())
            self.events.record(event = 'failed', job_id = delivery.message.message_id,
                error_code = settings.fault_code, fault = fault, **delivery.fields)
        if isinstance(output, Completed):
            if output.won:
                self.record_reuse(delivery)
            return output.answer
        if decision.action in ('ACK', 'FAIL'):
            row = delivery.row
            return (dict(failure = dict(code = row['error'], conflict = row['conflict'])) if row and row['state'] == 'failed'
                    else dict(id = delivery.message.message_id, status = row['state'] if row else 'queued'))
        if decision.action == 'ADVANCE':
            return output
        return await self.execute(delivery)

    async def execute(self, delivery: Delivery) -> dict | Transfer | Forwarded:
        if delivery.message.kind != PROBE:
            self.events.record(event = 'started', job_id = delivery.message.message_id,
                queue_s = delivery.queue_seconds, **delivery.fields)
        start = time.monotonic()
        result = await invoke(delivery.handler.run, delivery.message, delivery.message.message_id, passing = INFRASTRUCTURE)
        delivery.handler_seconds = time.monotonic() - start
        return result

    def record_reuse(self, delivery: Delivery) -> None:
        self.events.record(event = 'finished', job_id = delivery.envelope.message_id,
            queue_s = delivery.queue_seconds, compute_s = 0., reason = 'reused', **delivery.fields)

    def fail_record(self, delivery: Delivery, code: str) -> tuple[dict | None, Completed | StoredTransfer | None]:
        handler, id = delivery.handler, delivery.envelope.message_id
        if not isinstance(handler, (DurableHandler, StagedHandler)):
            raise TypeError('Failing a job row requires a durable or staged handler.')
        output = handler.stored_output(delivery.message) if isinstance(delivery.message, Message) else None
        with handler.locked():
            if not self.current_step(delivery):
                return self.jobs.get(id), None
            if not isinstance(output, Completed):
                self.jobs.failed(id, now = self.clock(), error = code)
            current = self.jobs.get(id)
            if isinstance(handler, StagedHandler) and current is not None and current['state'] in ('done', 'failed'):
                handler.cleanup(id)
        return current, output

    async def end_job(self, delivery: Delivery, code: str, token: str) -> None:
        """End an invalid or unavailable job without invoking its handler again."""
        def end():
            with delivery.handler.locked():
                if not self.current_step(delivery):
                    return
                self.jobs.failed(delivery.envelope.message_id, now = self.clock(), error = code)
                if isinstance(delivery.handler, StagedHandler):
                    delivery.handler.cleanup(delivery.envelope.message_id)
        await asyncio.to_thread(end)
        service, classification = self.events.classify(delivery.queue, delivery.envelope.kind, delivery.row['source'])
        self.events.record(service = service, job_class = classification, event = 'failed',
            job_id = delivery.envelope.message_id, message_id = delivery.envelope.message_id, queue = delivery.queue,
            error_code = code, fault = token)

    async def settle_invalid(self, delivery: Delivery, error: Exception) -> None:
        settings = self.client.topology.queues[delivery.queue]
        token = self.events.faults.record('broker_message_invalid', str(error),
            job_id = delivery.envelope.message_id if has_job_row(delivery.handler) else None, evidence = delivery.evidence(), place = place_of(error))
        if has_job_row(delivery.handler):
            await self.end_job(delivery, settings.fault_code, token)
        if self.jobs is not None:
            self.record_state()
        await delivery.locks.aclose()
        await self.reject_invalid(delivery.queue, delivery.incoming)

    async def settle_failure(self, delivery: Delivery, error: Exception) -> None:
        if not delivery.fields and delivery.envelope.kind != PROBE:
            await self.settle_invalid(delivery, error)
            return
        settings = self.client.topology.queues[delivery.queue]
        code = error.code if isinstance(error, PlayerError) else settings.fault_code
        fault = error.fault if isinstance(error, PlayerError) else self.faults.record(code,
            f'{type(error).__name__}: {error}', job_id = delivery.envelope.message_id,
            evidence = dict(delivery.evidence(), input = body_evidence(delivery.message) if not has_job_row(delivery.handler)
                            else delivery.handler.evidence(delivery.message)), place = place_of(error))
        if isinstance(delivery.handler, RowHandler) and isinstance(delivery.message, Message):
            await invoke(delivery.handler.exhausted, delivery.message, delivery.message.message_id, passing = INFRASTRUCTURE)
        current, reused = await asyncio.to_thread(self.fail_record, delivery, code) if has_job_row(delivery.handler) else (None, None)
        if isinstance(reused, Completed) and reused.won:
            self.record_reuse(delivery)
        answer = (dict(id = delivery.envelope.message_id, status = 'done') if current and current['result'] else
                  dict(failure = dict(code = code, **(dict(message = str(error)) if isinstance(error, PlayerError) else {}))))
        if isinstance(error, CommandError):
            answer['failure'].update(status_code = error.status_code, headers = error.headers)
        if not delivery.fields:
            service, classification = self.events.classify(delivery.queue, delivery.envelope.kind,
                None if delivery.row is None else delivery.row['source'])
            delivery.fields = dict(service = service, job_class = classification, queue = delivery.queue,
                                   message_id = delivery.envelope.message_id)
        if not current or not current['result']:
            self.events.record(event = 'failed', job_id = delivery.envelope.message_id, error_code = code, fault = fault,
                queue_s = delivery.queue_seconds, compute_s = time.monotonic() - delivery.began, **delivery.fields)
        await self.acknowledge(delivery, answer)

    def commit_step(self, delivery: Delivery, destination: Stage, message: Message) -> int | None:
        with delivery.handler.locked():
            return self.jobs.transfer(self.pool, Stage(delivery.queue, delivery.message.kind),
                delivery.incoming.job_step, destination, message, delivery.incoming.priority)

    async def transfer(self, delivery: Delivery, answer: Transfer) -> tuple[dict, dict | None]:
        if (not isinstance(delivery.handler, StagedHandler) or answer.destination not in delivery.handler.destinations
                or answer.message.message_id != delivery.message.message_id or str(answer.message.kind) != answer.destination.kind):
            raise ValueError('A handler may publish only the same job over a declared stage edge.')
        row = await asyncio.to_thread(self.commit_step, delivery, answer.destination, answer.message)
        if row is None:
            current = await asyncio.to_thread(self.jobs.get, delivery.message.message_id)
            return dict(id = delivery.message.message_id, status = current['state']), None
        if not await self.jobs.outbox.dispatch(self.client, row):
            return dict(id = delivery.message.message_id, status = 'queued'), None
        return dict(id = delivery.message.message_id, status = 'queued'), dict(destination = answer.destination.queue, reason = answer.reason)

    async def settle(self, delivery: Delivery, answer: dict | Transfer | Forwarded) -> None:
        if isinstance(answer, Forwarded):
            if isinstance(delivery.handler, ForwardingHandler):
                row = await run_threaded(delivery.handler.forward, delivery.queue, answer,
                                         delivery.message, delivery.incoming.priority)
                await delivery.locks.aclose()
                if self.jobs is not None:
                    self.record_state()
                if not await delivery.handler.commands.outbox.dispatch(self.client, row):
                    # The committed outbox owns the retry. No transfer has been confirmed yet.
                    await delivery.incoming.ack()
                    return
            self.events.record(event = "transferred", job_id = delivery.message.message_id, destination = answer.queue,
                               reason = answer.reason, queue_s = delivery.queue_seconds,
                               compute_s = time.monotonic() - delivery.began, **delivery.fields)
            await delivery.incoming.ack()
            return
        event, outcome = 'finished', {}
        if isinstance(answer, Transfer):
            try:
                answer, outcome = await self.transfer(delivery, answer)
            except (QueueFull, BrokerUnavailable):
                await self.requeue(delivery.incoming)
                return
            event = 'transferred'
        if (outcome is not None and delivery.message.kind != PROBE
                and (delivery.decision is None or delivery.decision.action not in ('ACK', 'FAIL'))):
            self.events.record(event = event, job_id = delivery.message.message_id,
                queue_s = delivery.queue_seconds, compute_s = time.monotonic() - delivery.began, **delivery.fields, **outcome)
        await self.acknowledge(delivery, answer)

    async def acknowledge(self, delivery: Delivery, answer: dict | None) -> None:
        if self.jobs is not None:
            self.record_state()
        handler = delivery.handler
        if isinstance(handler, CallbackHandler) or (isinstance(handler, WakeupHandler) and "failure" in answer):
            if isinstance(handler, WakeupHandler):
                exhausted = delivery.attempt >= self.client.topology.queues[delivery.queue].wire_limit
                output = await asyncio.to_thread(handler.renew, delivery.message, exhausted)
            else:
                output = await asyncio.to_thread(handler.finish, delivery.message, answer, delivery.handler_seconds)
            await delivery.locks.aclose()
            if output is not None:
                await handler.commands.outbox.dispatch(self.client, output)
        elif isinstance(handler, CommandHandler):
            answer = await asyncio.to_thread(handler.commands.finish, delivery.envelope.message_id, answer)
            if isinstance(handler, RoomHandler) and isinstance(delivery.message, Message):
                try:
                    await handler.notify(delivery.message, answer)
                except (BrokerUnavailable, QueueFull):
                    await self.requeue(delivery.incoming)
                    return
        await delivery.incoming.ack()

    async def stop(self) -> None:
        try:
            await self.consumers.stop()
        finally:
            for sender in self.senders:
                sender.cancel()
            await asyncio.gather(*self.senders, return_exceptions = True)
            self.senders.clear()


class ConsumerProcess(Protocol):
    consumers: Consumers

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
