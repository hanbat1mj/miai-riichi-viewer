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
"""The single retained typed input used to reconstruct every preparation transfer."""

from contextlib import AbstractContextManager
import gzip
import json
from pathlib import Path

from miai.riichi.edit_requests import edit_id
from miai.riichi.review_requests import review_id
from miai.riichi.review_store import REVIEW_ID, ReviewStore, file_lock, write_payload
from miai.server.broker.jobs import JobTable
from miai.riichi.messages import EditReview, Kind, PrepareRun
from miai.server.broker.messages import Message
from miai.server.broker.schemas import Schemas

GENERAL, INTERACTIVE = 'riichi.prepare.v4', 'riichi.prepare.interactive.v5'
PREPARE_QUEUES = (GENERAL, INTERACTIVE)


def content_id(body: PrepareRun, model: str, *, history_belief: str) -> str:
    request = body.request
    if isinstance(request, EditReview):
        return edit_id(request, model, history_belief = history_belief)
    return review_id(request, model)


class PrepareInputs:
    def __init__(self, archive: ReviewStore, jobs: JobTable, *, schemas: Schemas) -> None:
        self.jobs, self.schemas = jobs, schemas
        self.directory = archive.directory / 'inputs'
        self.directory.mkdir(exist_ok = True)
        self.lock = self.directory / '.lock'

    def locked(self) -> AbstractContextManager[None]:
        return file_lock(self.lock)

    def path(self, id: str) -> Path:
        if REVIEW_ID.fullmatch(id) is None:
            raise ValueError('A preparation input requires a server content id.')
        return self.directory / f'{id}.json.gz'

    def write(self, id: str, queue: str, message: Message) -> None:
        """The caller holds this input store's lock through admission and replacement."""

        if message.kind != Kind.PREPARE:
            raise ValueError('Only a strict Prepare request is retained as a stage input.')
        write_payload(self.path(id), dict(queue = queue, kind = str(message.kind), message_id = id,
            request_id = message.request_id, enqueued_at = message.enqueued_at, body = message.body.model_dump()))

    def read(self, id: str) -> tuple[str, Message]:
        with gzip.open(self.path(id), 'rt', encoding = 'utf-8') as stream:
            value = json.load(stream)
        if (set(value) != {'queue', 'kind', 'message_id', 'request_id', 'enqueued_at', 'body'}
                or value['message_id'] != id or value['kind'] != Kind.PREPARE.value
                or value['queue'] not in PREPARE_QUEUES):
            raise ValueError('Invalid retained preparation input.')
        return value['queue'], Message(id, value['request_id'], value['enqueued_at'], Kind.PREPARE,
                                       PrepareRun.model_validate(value['body']), schemas = self.schemas)

    def remove(self, id: str) -> None:
        with self.locked():
            row = self.jobs.get(id)
            if row is None or row['state'] not in ('done', 'failed'):
                raise ValueError('Only a terminal job can release its preparation input.')
            self.path(id).unlink(missing_ok = True)

    def sweep(self) -> int:
        gone = 0
        for path in self.directory.glob('*.json.gz'):
            id = path.name.split('.')[0]
            with self.locked():
                row = self.jobs.get(id)
                if row is None or row['state'] in ('done', 'failed'):
                    path.unlink(missing_ok = True)
                    gone += 1
        return gone
