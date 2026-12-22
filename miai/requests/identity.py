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
"""Request and fault identities shared by every recorder in one process."""

from __future__ import annotations

import secrets
import threading
import time
from typing import Callable


def scope_facts(scope: dict) -> dict:
    return scope.setdefault("state", {}).setdefault("request_log", {})


def facts(request) -> dict:
    """Server-owned facts of this request or socket, collected in its ASGI scope."""

    return scope_facts(request.scope)


class RequestIdentity:
    def __init__(self, *, clock: Callable[[], float] = time.time,
                 random_bytes: Callable[[int], bytes] = secrets.token_bytes) -> None:
        self.clock = clock
        self.random_bytes = random_bytes
        self.boot = self.request_id()
        self.faults_numbered = 0
        self.numbering = threading.Lock()

    def fault_number(self) -> int:
        """The next fault occurrence's number in this process."""

        with self.numbering:
            self.faults_numbered += 1
            return self.faults_numbered

    def request_id(self) -> str:
        return f"{self.clock():.3f}-{self.random_bytes(16).hex()}"
