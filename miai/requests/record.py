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
"""Desktop job events and diagnostic record schema."""

from __future__ import annotations

import math
from typing import Literal, NotRequired, TypedDict, get_args

from miai.requests.fields import FUNCTIONS, JOB_EVENTS, JOB_FUNCTIONS

SCHEMA = 1


class Record(TypedDict):
    v: int
    t: float
    kind: str
    service: str


JobClass = TypedDict("JobClass", {"class": str})
DeliveryStage = Literal['prepare', 'review', 'fetch', 'seat', 'table']
DELIVERY_STAGES = frozenset(get_args(DeliveryStage))


class JobRecord(Record, JobClass):
    event: Literal["queued", "started", "finished", "transferred", "failed", "expired", "watchdog", "redelivered"]
    stage: NotRequired[DeliveryStage]
    destination: NotRequired[str]
    job_id: NotRequired[str]
    message_id: NotRequired[str]
    enqueued_at: NotRequired[float]
    attempt: NotRequired[int]
    queue_s: NotRequired[float]
    compute_s: NotRequired[float]
    worker: NotRequired[str]
    reason: NotRequired[str]
    queue: NotRequired[str]
    budget_s: NotRequired[float]
    expected_s: NotRequired[float]
    error_code: NotRequired[str]
    fault: NotRequired[str]


def validate_job(record: dict) -> None:
    """Validate the event variants once, including records emitted outside a worker."""

    if record["service"] not in FUNCTIONS or record["class"] not in JOB_FUNCTIONS or record["event"] not in JOB_EVENTS:
        raise ValueError("Unknown job service, class or event")
    if "request_id" in record:
        raise ValueError("A job is identified by job_id, without a request id")
    if 'stage' in record and (type(record['stage']) is not str or record['stage'] not in DELIVERY_STAGES):
        raise ValueError('Unknown delivery stage')
    if record['event'] == 'transferred':
        if not isinstance(record.get('destination'), str) or not record['destination']:
            raise ValueError('A transfer needs its destination queue')
    elif 'destination' in record:
        raise ValueError('Only a transfer names a destination queue')
    if not isinstance(record.get("job_id"), str) or not record["job_id"]:
        raise ValueError("A job event needs its job id")
    if not record.get('worker'):
        raise ValueError('A worker event needs its worker.')
    if record['event'] == 'redelivered' and (type(record.get('attempt')) is not int or record['attempt'] <= 0 or not record.get('message_id')):
        raise ValueError('Redelivery needs a positive count and message id.')
    if record['event'] == 'watchdog':
        if (any(type(record.get(key)) not in (int, float) or not math.isfinite(record[key]) or record[key] < 0
                       for key in ('budget_s', 'expected_s', 'compute_s'))):
            raise ValueError('A watchdog attempt needs finite nonnegative timings.')


def build_job_record(*, service: str, job_class: str, event: str, now: float, worker: str,
                     job_id: str | None = None, message_id: str | None = None,
                     enqueued_at: float | None = None, attempt: int | None = None, queue_s: float | None = None,
                     compute_s: float | None = None, fault: str | None = None, error_code: str | None = None,
                     reason: str | None = None,
                     queue: str | None = None, budget_s: float | None = None, expected_s: float | None = None,
                     stage: str | None = None, destination: str | None = None) -> JobRecord:
    record = dict(v = SCHEMA, t = round(now, 3), kind = "job", service = service, **{"class": job_class}, event = event)
    fields = dict(worker = worker, job_id = job_id, message_id = message_id,
                  enqueued_at = enqueued_at, attempt = attempt, queue_s = queue_s, compute_s = compute_s, fault = fault,
                  error_code = error_code, reason = reason, queue = queue, budget_s = budget_s, expected_s = expected_s,
                  stage = stage, destination = destination)
    record.update({key: value for key, value in fields.items() if value is not None})
    validate_job(record)
    return record
