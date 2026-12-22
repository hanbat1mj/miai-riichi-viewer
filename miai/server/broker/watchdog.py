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
"""Report slow desktop deliveries without interrupting their owners."""

import logging

from miai.server.broker.deadline import Deadline
from miai.server.broker.jobs import Stage

LOGGER = logging.getLogger(__name__)


class Watchdog(Deadline):
    def estimate_failed(self, id: str, queue: str) -> None:
        # Keep monitoring against the last estimate for this delivery.
        LOGGER.exception('Worker watchdog estimate read failed: job=%s queue=%s', id, queue)

    def expired(self, queue: str, envelope, stage: Stage | None, fields: dict, elapsed: float,
                budget: float, expected_seconds: float) -> None:
        # Desktop workers share the server process. The owning thread must settle its result.
        id = envelope.message_id
        LOGGER.warning('Worker watchdog: job=%s queue=%s elapsed=%s budget=%s expected=%s',
                       id, queue, elapsed, budget, expected_seconds)
        try:
            self.events.record(event = 'watchdog', job_id = id, compute_s = elapsed,
                               budget_s = budget, expected_s = expected_seconds, **fields)
        except Exception:
            LOGGER.exception('Worker watchdog reporting failed: job=%s queue=%s', id, queue)
