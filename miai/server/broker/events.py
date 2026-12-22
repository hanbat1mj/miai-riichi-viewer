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
"""Broker envelopes mapped to the shared request writer's job records."""

from __future__ import annotations

from typing import Callable

from miai.requests.fields import FUNCTIONS, JOB_FUNCTIONS, record_functions
from miai.requests.sender import RequestLogSender
from miai.server.broker.messages import Message
from miai.server.broker.schemas import NO_SOURCE, Schemas
from miai.server.broker.topology import Topology
from miai.server.faults import Faults, place_of

Classifier = Callable[[str, str | None], str]


def record_job(sender: RequestLogSender, faults: Faults, *, service: str, job_class: str, event: str, **fields) -> None:
    try:
        # False is a dropped datagram, represented by the sender's next gap
        # counter. A serialization/record-construction defect is our fault.
        sender.job(service = service, job_class = job_class, event = event, **fields)
    except Exception as error:
        faults.record("broker_job_log_failed", f"{type(error).__name__}: {error}",
            evidence = dict(record_repr = repr(dict(service = service, job_class = job_class, event = event, fields = fields))), place = place_of(error))
        raise


class JobEvents:
    def __init__(self, sender: RequestLogSender, faults: Faults, topology: Topology, *, classifiers: dict[str, Classifier], schemas: Schemas) -> None:
        games = {queue.game for queue in topology.queues.values() if queue.game is not None}
        if not classifiers or not set(classifiers) <= games or not all(callable(callback) for callback in classifiers.values()):
            raise ValueError("Job classifiers must cover a nonempty subset of the configured games.")
        self.sender, self.faults, self.topology, self.classifiers = sender, faults, topology, dict(classifiers)
        self.schemas = schemas

    def record(self, *, service: str, job_class: str, event: str, **fields) -> None:
        record_job(self.sender, self.faults, service = service, job_class = job_class, event = event, **fields)

    def classify(self, queue: str, kind: str, source: str | None) -> tuple[str, str]:
        game = self.topology.queues[queue].game
        service, classification = ("broker", "queue") if game is None else (game, self.classifiers[game](kind, source))
        if type(classification) is not str or classification not in JOB_FUNCTIONS:
            raise ValueError(f"Unknown job class from {service}'s classifier.")
        functions = record_functions(dict(kind = "job", service = service, **{"class": classification}))
        if not set(functions) <= set(FUNCTIONS[service]):
            raise ValueError(f"Job class {classification} has no health function in {service}.")
        return service, classification

    def message_fields(self, queue: str, message: Message) -> dict:
        stage = self.schemas.definition(message.kind).stage
        service, classification = self.classify(queue, message.kind, self.source(message))
        return dict(service = service, job_class = classification, message_id = message.message_id,
                    enqueued_at = message.enqueued_at, stage = stage, queue = queue)

    def source(self, message: Message) -> str | None:
        source = self.schemas.definition(message.kind).source
        return None if source is NO_SOURCE else source(message.body)
