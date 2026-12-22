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
"""Desktop Mahjong Soul imports against a scripted site, with no network or challenge computation."""

import asyncio
from contextlib import closing
from functools import partial
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi import FastAPI

from miai.riichi.game_logs import GameLogs
from miai.riichi.local import majsoul
from miai.riichi.local.analysis import read_desktop_link
from miai.riichi.review_requests import MAJSOUL_HOSTS, LogOrigins
from miai.server.broker.commands import RECEIPT_CHECKED_AT, digest
from miai.server.database import Database
from miai.server.errors import PlayerError, error_envelope

LINK = 'https://game.maj-soul.com/1/?paipu=fixture'
RECORD = dict(log = dict(name = ['東', '南', '西'], log = [[]]), seat = None)
RECEIPT = dict(receipt = 'pending')
READ = majsoul.PendingRead(RECEIPT['receipt'], 500)


@pytest.fixture
def local(monkeypatch, tmp_path):
    challenge = Mock()
    challenge.Challenge.from_dict.return_value.parameters.data = RECEIPT
    challenge.Challenge.from_dict.return_value.parameters.expires_at = READ.expires_at
    challenge.Payload.return_value.to_base64.return_value = 'test-proof'
    monkeypatch.setattr(majsoul, 'altcha', challenge)
    with closing(Database(tmp_path / 'viewer.sqlite')) as database:
        yield dict(pending = majsoul.PendingReads(database), logs = GameLogs(tmp_path / 'games'),
                   origins = LogOrigins(database))


async def delivered(local):
    response = await majsoul.read_link(LINK, **local)
    send = AsyncMock()
    await response({'type': 'http'}, AsyncMock(), send)
    assert send.await_args.args[0]['type'] == 'http.response.body'
    local['pending'].received(response.headers[majsoul.DELIVERY])
    return json.loads(send.await_args.args[0]['body'])


@pytest.fixture
def read(monkeypatch, local):
    monkeypatch.setattr(majsoul.asyncio, 'sleep', AsyncMock())
    client = httpx.AsyncClient

    def run(*responses):
        replies = iter((httpx.Response(200, json = {}), *responses))
        calls = []

        def send(request):
            calls.append((request.method, str(request.url)))
            if request.method == 'POST':
                assert json.loads(request.content) == dict(link = LINK)
                assert 'x-miai-receipt' not in request.headers
                if request.url.path == '/api/logs':
                    assert local['pending'].lookup(digest(LINK)) == READ
                    assert request.headers['x-human-check'] == 'altcha test-proof'
                else:
                    assert 'x-human-check' not in request.headers
            else:
                assert request.headers['x-miai-receipt'] == RECEIPT['receipt']
                assert 'x-human-check' not in request.headers
            answer = next(replies, None)
            assert answer is not None, f'Unexpected extra request: {calls}'
            if isinstance(answer, httpx.TransportError):
                raise answer
            return answer

        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(client, transport = httpx.MockTransport(send)))
        try:
            return asyncio.run(delivered(local))
        finally:
            assert calls == [('POST', majsoul.ORIGIN + '/api/logs/challenge'), ('POST', majsoul.ORIGIN + '/api/logs')] + [
                ('GET', majsoul.ORIGIN + '/api/commands')] * (len(responses) - 1)

    return run


def sealed():
    return httpx.Response(503, text = 'Service Unavailable', headers = {'X-Miai-Retry': 'handover', 'Retry-After': '1'})


def test_handover_only_retries_a_post_explicitly_refused_at_the_edge(local, monkeypatch):
    paths = []
    immediate = sealed()
    immediate.headers['Retry-After'] = '0'
    replies = iter([immediate, httpx.Response(200, json = {}), sealed(), httpx.ReadError('lost'),
                    httpx.Response(202, json = RECEIPT), httpx.Response(200, json = RECORD)])

    def send(request):
        path = request.url.path
        paths.append(path)
        if request.method == 'POST':
            assert json.loads(request.content) == dict(link = LINK)
        if path == '/api/logs':
            assert request.headers['x-human-check'] == 'altcha test-proof'
            assert local['pending'].lookup(digest(LINK)) == READ
        if path == '/api/commands':
            assert request.method == 'GET' and request.headers['x-miai-receipt'] == READ.receipt
        reply = next(replies)
        if isinstance(reply, httpx.TransportError):
            raise reply
        return reply

    sleep = AsyncMock()
    monkeypatch.setattr(majsoul.asyncio, 'sleep', sleep)
    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(send)))
    assert asyncio.run(delivered(local)) == RECORD
    assert paths == ['/api/logs/challenge'] * 2 + ['/api/logs'] * 2 + ['/api/commands'] * 2
    assert [call.args for call in sleep.await_args_list] == [(1,), (1,), (.1,)]
    majsoul.altcha.solve_challenge.assert_called_once()
    assert local['pending'].lookup(digest(LINK)) is None


@pytest.mark.parametrize('blocked', ['/api/logs/challenge', '/api/logs'])
def test_continuous_handover_leaves_no_unissued_receipt(local, monkeypatch, blocked):
    paths = []

    def send(request):
        path = request.url.path
        paths.append(path)
        return sealed() if path == blocked else httpx.Response(200, json = {})

    monkeypatch.setattr(majsoul.asyncio, 'sleep', AsyncMock())
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 40.])))
    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(send)))
    with pytest.raises(PlayerError) as refusal:
        asyncio.run(delivered(local))
    assert refusal.value.code == 'log_fetch_busy'
    assert paths.count(blocked) == 2 and '/api/commands' not in paths
    assert local['pending'].lookup(digest(LINK)) is None


def test_cancelled_handover_does_not_retry_or_leave_a_pending_read(local, monkeypatch):
    async def run():
        paths = []
        waiting, resume = asyncio.Event(), asyncio.Event()

        async def delay(seconds):
            assert seconds == 1
            waiting.set()
            await resume.wait()

        def send(request):
            paths.append(request.url.path)
            return sealed() if request.url.path == '/api/logs' else httpx.Response(200, json = {})

        monkeypatch.setattr(majsoul.asyncio, 'sleep', delay)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(send)))
        reading = asyncio.create_task(delivered(local))
        await asyncio.wait_for(waiting.wait(), 3)
        reading.cancel()
        resume.set()
        with pytest.raises(asyncio.CancelledError):
            await reading
        assert paths == ['/api/logs/challenge', '/api/logs']
        assert local['pending'].lookup(digest(LINK)) is None

    asyncio.run(run())


def test_transient_outages_retry_only_the_receipt_and_do_not_guess_a_seat(read):
    answer = read(httpx.Response(202, json = RECEIPT),
                  httpx.Response(503, headers = {'X-Miai-Retry': 'handover'}),
                  httpx.ReadError('connection lost'), httpx.Response(202, json = RECEIPT),
                  httpx.Response(200, json = RECORD))
    assert answer == RECORD


@pytest.mark.parametrize('status', [502, 503, 504])
def test_proxy_failure_after_acceptance_retries_the_receipt(read, status):
    answer = read(httpx.Response(202, json = RECEIPT), httpx.Response(status, text = 'upstream unavailable'),
                  httpx.Response(200, json = RECORD))
    assert answer == RECORD


def test_malformed_service_reply_is_not_a_proxy_outage(read, local):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT), httpx.Response(503, headers = {'X-Miai-Protocol': 'fixture'}))
    assert refusal.value.code == 'log_fetch_failed'
    assert local['pending'].lookup(digest(LINK)) == READ


@pytest.mark.parametrize(('status', 'code'), [(500, 'internal_error'), (503, 'service_unavailable')])
def test_a_site_error_is_not_a_final_record_refusal(read, local, status, code):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT), httpx.Response(status, json = error_envelope(code, 'Unavailable')))
    assert refusal.value.code == code
    assert local['pending'].lookup(digest(LINK)) == READ


def test_pending_response_resets_the_outage_window(read, monkeypatch):
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 45.])))
    answer = read(httpx.Response(202, json = RECEIPT), httpx.ReadTimeout('first outage'),
                  httpx.Response(202, json = RECEIPT), httpx.ReadTimeout('second outage'),
                  httpx.Response(200, json = RECORD))
    assert answer == RECORD


def test_continuous_outage_ends_with_busy_after_thirty_seconds(read, local, monkeypatch):
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 39., 40.])))
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT), httpx.ConnectError('offline'), httpx.ReadTimeout('offline'),
             httpx.ReadTimeout('offline'))
    assert refusal.value.code == 'log_fetch_busy'
    assert local['pending'].lookup(digest(LINK)) == READ


def test_immediate_result_keeps_dealer_viewpoint(read, local):
    answer = dict(RECORD, seat = 0)
    assert read(httpx.Response(200, json = answer)) == answer
    assert local['pending'].lookup(digest(LINK)) is None


@pytest.mark.parametrize('response', [
    httpx.ReadTimeout('lost acknowledgement'), httpx.Response(503, text = 'gateway unavailable'),
    httpx.Response(503, headers = {'X-Miai-Retry': 'handover'}),
])
def test_lost_submission_acknowledgement_resumes_the_signed_receipt(read, local, response):
    assert read(response, httpx.Response(202, json = RECEIPT), httpx.Response(200, json = RECORD)) == RECORD
    assert local['pending'].lookup(digest(LINK)) is None


@pytest.mark.parametrize('response', [
    httpx.Response(202, json = {}), httpx.Response(200, json = {'log': RECORD['log']}),
    httpx.Response(202, json = dict(receipt = 'other')),
])
def test_malformed_acknowledgement_neither_resubmits_nor_replaces_the_receipt(read, local, response):
    with pytest.raises(PlayerError) as refusal:
        read(response)
    assert refusal.value.code == 'log_fetch_failed'
    assert local['pending'].lookup(digest(LINK)) == READ


@pytest.mark.parametrize(('status', 'code'), [(429, 'link_limit'), (503, 'log_fetch_busy')])
def test_explicit_refusal_does_not_leave_an_unissued_receipt(read, local, status, code):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(status, json = error_envelope(code, 'Refused')))
    assert refusal.value.code == code
    assert local['pending'].lookup(digest(LINK)) is None


def rejected_proof():
    return httpx.Response(403, json = error_envelope('human_check_failed', 'Refused'))


def test_a_replayed_proof_can_already_have_a_receipt(read, local):
    assert read(rejected_proof(), unknown(499), httpx.Response(202, json = RECEIPT),
                httpx.Response(200, json = RECORD)) == RECORD
    assert local['pending'].lookup(digest(LINK)) is None


def test_a_rejected_proof_reports_the_refusal_when_the_receipt_remains_unknown(read, local):
    with pytest.raises(PlayerError) as refusal:
        read(rejected_proof(), unknown(501))
    assert refusal.value.code == 'human_check_failed'
    assert local['pending'].lookup(digest(LINK)) is None


def test_a_rejected_proof_keeps_its_receipt_when_the_lookup_cannot_finish(read, local, monkeypatch):
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 40.])))
    with pytest.raises(PlayerError) as refusal:
        read(rejected_proof(), unknown(500), httpx.ConnectError('offline'))
    assert refusal.value.code == 'log_fetch_busy'
    assert local['pending'].lookup(digest(LINK)) == READ


def test_no_submission_without_durable_receipt(local, monkeypatch):
    paths = []
    def site(request):
        paths.append(request.url.path)
        return httpx.Response(200, json = {})
    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
    monkeypatch.setattr(local['pending'], 'save', Mock(side_effect = OSError('disk full')))
    with pytest.raises(OSError):
        asyncio.run(delivered(local))
    assert paths == ['/api/logs/challenge']


@pytest.mark.parametrize(('status', 'code'), [(404, 'log_not_found'), (429, 'link_limit'), (502, 'log_fetch_failed'),
                                              (503, 'log_fetch_quota'), (503, 'log_fetch_busy')])
def test_business_refusals_keep_their_code_and_end_polling(read, local, status, code):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT), httpx.Response(status, json = error_envelope(code, 'Refused')))
    assert (refusal.value.code, refusal.value.message) == (code, 'Refused')
    assert local['pending'].lookup(digest(LINK)) is None


def unknown(checked):
    return httpx.Response(404, headers = {RECEIPT_CHECKED_AT: str(checked)},
                          json = error_envelope('invalid_request', 'Unknown receipt.'))


def test_early_lookup_cannot_discard_a_late_submission(read, local):
    assert read(httpx.ReadTimeout('lost'), unknown(499), unknown(500), httpx.Response(202, json = RECEIPT),
                httpx.Response(200, json = RECORD)) == RECORD
    assert local['pending'].lookup(digest(LINK)) is None


def test_a_missing_receipt_survives_a_lookup_outage(read, local, monkeypatch):
    monkeypatch.setattr(majsoul, 'time', SimpleNamespace(monotonic = Mock(side_effect = [10., 40.])))
    with pytest.raises(PlayerError) as refusal:
        read(httpx.ReadTimeout('lost'), unknown(410), unknown(440))
    assert refusal.value.code == 'log_fetch_busy'
    assert majsoul.PendingReads(local['pending'].database).lookup(digest(LINK)) == READ


def test_a_stored_worker_failure_finishes_the_attempt(read, local):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT),
             httpx.Response(500, headers = {RECEIPT_CHECKED_AT: '480'},
                            json = error_envelope('internal_error', 'The operation failed.')))
    assert refusal.value.code == 'log_fetch_failed'
    assert local['pending'].lookup(digest(LINK)) is None


def test_unknown_receipt_allows_a_fresh_explicit_read_without_reposting(read, local):
    with pytest.raises(PlayerError) as refusal:
        read(httpx.Response(202, json = RECEIPT),
             unknown(501))
    assert refusal.value.code == 'invalid_request'
    assert local['pending'].lookup(digest(LINK)) is None
    assert read(httpx.Response(200, json = RECORD)) == RECORD


def test_a_failed_library_write_keeps_the_original_receipt(read, local, monkeypatch):
    with monkeypatch.context() as failed:
        failed.setattr(local['origins'], 'note', Mock(side_effect = OSError('disk full')))
        with pytest.raises(OSError):
            read(httpx.Response(202, json = RECEIPT), httpx.Response(200, json = RECORD))
    assert local['pending'].lookup(digest(LINK)) == READ


async def disconnected_page(local, close):
    async def receive():
        await close.wait()
        return {'type': 'http.disconnect'}
    gateway = SimpleNamespace(request_facts = lambda request: {}, logs = local['logs'], origins = local['origins'])
    request = SimpleNamespace(app = SimpleNamespace(state = SimpleNamespace(gateway = gateway)), receive = receive)
    response = await asyncio.wait_for(read_desktop_link(request, LINK, pending = local['pending']), 3)
    assert response.status_code == 499


def test_disconnecting_during_proof_stops_waiting_without_submitting(local, monkeypatch):
    release, stopped = Event(), Event()
    async def run():
        loop, close = asyncio.get_running_loop(), asyncio.Event()
        def solve(challenge, derive):
            derive(challenge.parameters, b'', b'')
            loop.call_soon_threadsafe(close.set)
            assert release.wait(5)
            try:
                derive(challenge.parameters, b'', b'')
            except asyncio.CancelledError:
                stopped.set()
                raise
            return Mock()
        def site(request):
            assert request.url.path == '/api/logs/challenge'
            return httpx.Response(200, json = {})
        majsoul.altcha.solve_challenge.side_effect = solve
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        try:
            await disconnected_page(local, close)
        finally:
            release.set()
    asyncio.run(run())
    assert stopped.is_set()
    majsoul.altcha.derive_key_pbkdf2.assert_called_once()
    majsoul.altcha.Payload.assert_not_called()
    assert local['pending'].lookup(digest(LINK)) is None


def test_disconnect_processed_just_before_proof_completes_does_not_submit(local, monkeypatch):
    close = asyncio.Event()
    threaded = asyncio.to_thread
    paths = []
    async def finish(fn, *args):
        if fn is majsoul.altcha.solve_challenge:
            close.set()
            await asyncio.sleep(0)
            return Mock()
        return await threaded(fn, *args)
    def site(request):
        paths.append(request.url.path)
        return httpx.Response(200, json = {})
    monkeypatch.setattr(majsoul.asyncio, 'to_thread', finish)
    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
    asyncio.run(disconnected_page(local, close))
    assert paths == ['/api/logs/challenge']


def test_disconnect_after_save_before_submission_does_not_charge(local, monkeypatch):
    async def run():
        close, paths = asyncio.Event(), []
        threaded = majsoul.run_threaded

        async def disconnect_after_save(operation, *args):
            result = await threaded(operation, *args)
            if operation == local['pending'].save:
                close.set()
            return result

        def site(request):
            paths.append(request.url.path)
            return httpx.Response(200, json = {} if request.url.path == '/api/logs/challenge' else RECORD)

        monkeypatch.setattr(majsoul, 'run_threaded', disconnect_after_save)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        await disconnected_page(local, close)
        assert paths == ['/api/logs/challenge']
        assert local['pending'].lookup(digest(LINK)) is None
        assert await delivered(local) == RECORD
        assert paths.count('/api/logs') == 1
    asyncio.run(run())


def test_cancellation_during_submission_keeps_the_receipt_before_detaching(local, monkeypatch):
    async def run():
        posted = asyncio.Event()
        respond = asyncio.Event()
        accepted = asyncio.Event()
        async def site(request):
            if request.url.path == '/api/logs/challenge':
                return httpx.Response(200, json = {})
            assert request.url.path == '/api/logs'
            posted.set()
            await respond.wait()
            accepted.set()
            return httpx.Response(202, json = RECEIPT)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        task = asyncio.create_task(delivered(local))
        await asyncio.wait_for(posted.wait(), 3)
        # Window disconnect, followed by shutdown while the HTTP request is in flight.
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        respond.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert accepted.is_set()
    asyncio.run(run())
    assert local['pending'].lookup(digest(LINK)) == READ


def test_disconnecting_during_polling_leaves_only_the_receipt_to_resume(local, monkeypatch):
    local['pending'].save(digest(LINK), READ)
    async def run():
        close = asyncio.Event()
        def site(request):
            assert request.method == 'GET' and request.headers['x-miai-receipt'] == RECEIPT['receipt']
            if not close.is_set():
                close.set()
                return httpx.Response(202, json = RECEIPT)
            return httpx.Response(200, json = RECORD)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        await disconnected_page(local, close)
        assert local['pending'].lookup(digest(LINK)) == READ
        assert await delivered(local) == RECORD
        assert local['pending'].lookup(digest(LINK)) is None
    asyncio.run(run())


def test_two_windows_join_one_submission_and_a_late_reply_cannot_clear_a_newer_read(local, monkeypatch):
    async def run():
        arrived = asyncio.Event()
        release = asyncio.Event()
        async def site(request):
            if request.url.path == '/api/logs/challenge':
                return httpx.Response(200, json = {})
            if request.url.path == '/api/logs':
                return httpx.Response(202, json = RECEIPT)
            assert request.headers['x-miai-receipt'] == RECEIPT['receipt']
            if not arrived.is_set():
                arrived.set()
                await release.wait()
            return httpx.Response(200, json = RECORD)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        first = asyncio.create_task(delivered(local))
        await asyncio.wait_for(arrived.wait(), 3)
        assert await asyncio.wait_for(delivered(local), 3) == RECORD
        local['pending'].save(digest(LINK), majsoul.PendingRead('next', 800))
        release.set()
        assert await first == RECORD
        assert local['pending'].lookup(digest(LINK)) == majsoul.PendingRead('next', 800)
        majsoul.altcha.solve_challenge.assert_called_once()
    asyncio.run(run())


def test_a_failed_response_write_preserves_the_receipt(local, monkeypatch):
    async def run():
        local['pending'].save(digest(LINK), READ)
        def site(request):
            assert request.method == 'GET' and request.headers['x-miai-receipt'] == READ.receipt
            return httpx.Response(200, json = RECORD)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        response = await majsoul.read_link(LINK, **local)
        send = AsyncMock(side_effect = [None, OSError('window closed')])
        with pytest.raises(OSError):
            await response({'type': 'http'}, AsyncMock(), send)
        assert local['pending'].lookup(digest(LINK)) == READ
        assert await delivered(local) == RECORD
        assert local['pending'].lookup(digest(LINK)) is None
    asyncio.run(run())


def test_a_silent_transport_drop_keeps_the_receipt_until_the_window_confirms(local, monkeypatch):
    async def run():
        app = FastAPI()
        pending = local['pending']
        majsoul.install_delivery(app, pending)
        key = digest(LINK)
        pending.save(key, READ)
        client = httpx.AsyncClient
        def site(request):
            assert request.method == 'GET' and request.headers['x-miai-receipt'] == READ.receipt
            return httpx.Response(200, json = RECORD)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(client, transport = httpx.MockTransport(site)))
        dropped = await majsoul.read_link(LINK, **local)
        await dropped({'type': 'http'}, AsyncMock(), AsyncMock())
        assert pending.lookup(key) == READ
        retried = await majsoul.read_link(LINK, **local)
        delivery = retried.headers[majsoul.DELIVERY]
        assert READ.receipt not in delivery and json.loads(retried.body) == RECORD
        async with client(transport = httpx.ASGITransport(app = app), base_url = 'http://localhost') as shell:
            async def confirm(value):
                response = await shell.post('/desktop/received', headers = {majsoul.DELIVERY: value})
                assert response.status_code == 204
            await confirm('unknown')
            await confirm(f"{key.hex()}.{digest('previous').hex()}")
            assert pending.lookup(key) == READ
            await confirm(delivery)
            assert pending.lookup(key) is None
            later = majsoul.PendingRead('next', 800)
            pending.save(key, later)
            await confirm(dropped.headers[majsoul.DELIVERY])
            assert pending.lookup(key) == later
    asyncio.run(run())


@pytest.mark.parametrize('step', ['save', 'put', 'note'])
def test_cancelled_local_writes_do_not_charge_again(local, monkeypatch, step):
    async def run():
        release, started = Event(), asyncio.Event()
        loop = asyncio.get_running_loop()
        owner = local[{'save': 'pending', 'put': 'logs', 'note': 'origins'}[step]]
        original = getattr(owner, step)
        def hold(*args):
            loop.call_soon_threadsafe(started.set)
            assert release.wait(3)
            return original(*args)
        paths = []
        def site(request):
            paths.append(request.url.path)
            return httpx.Response(200, json = {} if request.url.path == '/api/logs/challenge' else RECORD)
        monkeypatch.setattr(owner, step, hold)
        monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
        task = asyncio.create_task(delivered(local))
        try:
            await asyncio.wait_for(started.wait(), 3)
            task.cancel()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        if step == 'save':
            assert paths == ['/api/logs/challenge']
            assert local['pending'].lookup(digest(LINK)) is None
        else:
            assert local['pending'].lookup(digest(LINK)) == READ
        assert await delivered(local) == RECORD
        assert paths.count('/api/logs') == 1
        assert local['pending'].lookup(digest(LINK)) is None
    asyncio.run(run())


@pytest.mark.parametrize('host', MAJSOUL_HOSTS)
@pytest.mark.parametrize('retry', ['same-host-root', 'canonical'])
def test_share_details_stay_local_and_do_not_split_an_unfinished_read(local, monkeypatch, host, retry):
    value = 'fixture_a1234_2'
    share = f'https://game.maj-soul.com/1/?paipu={value}'
    paths = []

    def site(request):
        paths.append(request.url.path)
        if request.method == 'GET':
            assert request.headers['x-miai-receipt'] == READ.receipt
            return httpx.Response(200, json = RECORD)
        assert json.loads(request.content) == {'link': share}
        if request.url.path == '/api/logs/challenge':
            return httpx.Response(200, json = {})
        return httpx.Response(500, json = error_envelope('internal_error', 'Site unavailable'))

    async def run():
        first = f'http://private@{host}:8080/other/path/?ref=local&paipu={value}&paipu=other#fragment'
        with pytest.raises(PlayerError):
            await majsoul.read_link(first, **local)
        assert local['pending'].lookup(digest(share)) == READ
        second = f'https://{host}/#?paipu=fixture%5Fa1234_2&tracking=local' if retry == 'same-host-root' else share
        reply = await majsoul.read_link(second, **local)
        assert json.loads(reply.body) == RECORD
        await reply({'type': 'http'}, AsyncMock(), AsyncMock())
        assert local['pending'].lookup(digest(share)) == READ
        local['pending'].received(reply.headers[majsoul.DELIVERY])
        assert local['pending'].lookup(digest(share)) is None
        assert paths == ['/api/logs/challenge', '/api/logs', '/api/commands']

    monkeypatch.setattr(majsoul.httpx, 'AsyncClient', partial(httpx.AsyncClient, transport = httpx.MockTransport(site)))
    asyncio.run(run())
