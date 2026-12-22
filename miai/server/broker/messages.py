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
"""Work identities and explicitly injected strict body schemas."""

from __future__ import annotations

from dataclasses import dataclass, InitVar
from enum import Enum
import math

from miai.server.broker.schemas import Body, REQUEST_ID, Schemas


class MessagePriority(Enum):
    """A stage that passes its job on keeps the job's priority."""

    NORMAL = 0
    HIGH = 5


@dataclass(frozen = True)
class Envelope:
    message_id: str
    request_id: str
    enqueued_at: float
    kind: str
    schemas: InitVar[Schemas]

    def __post_init__(self, schemas: Schemas) -> None:
        if type(self.message_id) is not str or not 0 < len(self.message_id) <= 255:
            raise ValueError('A broker message needs a nonempty idempotency key of at most 255 characters.')
        if type(self.request_id) is not str or REQUEST_ID.fullmatch(self.request_id) is None:
            raise ValueError('A broker message needs a canonical server-minted request id.')
        if type(self.enqueued_at) not in (int, float) or not math.isfinite(self.enqueued_at) or self.enqueued_at < 0:
            raise ValueError('A broker message needs a finite enqueue timestamp.')
        schemas.definition(self.kind)
        object.__setattr__(self, "kind", str(self.kind))


@dataclass(frozen = True)
class Message:
    message_id: str
    request_id: str
    enqueued_at: float
    kind: str
    body: Body
    schemas: InitVar[Schemas]

    def __post_init__(self, schemas: Schemas) -> None:
        Envelope(self.message_id, self.request_id, self.enqueued_at, self.kind, schemas = schemas)
        object.__setattr__(self, "kind", str(self.kind))
        if type(self.body) is not schemas.definition(self.kind).model:
            raise ValueError("A message's kind and strict body schema must agree.")


@dataclass(frozen = True)
class JobMessage(Message):
    """A retried publish keeps its step. A new admission or transfer gets a new one."""

    job_step: int

    @classmethod
    def at_step(cls, message: Message, step: int, *, schemas: Schemas) -> JobMessage:
        return cls(message.message_id, message.request_id, message.enqueued_at, message.kind,
                   message.body, schemas = schemas, job_step = step)
