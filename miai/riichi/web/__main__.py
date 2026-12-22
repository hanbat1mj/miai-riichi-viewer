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
"""The public web edition's server: the desktop viewer's own engine and workers behind the gate (gate.py).

It listens on 127.0.0.1 only and serves no page. What visitors ask is not logged, and what it computes for them is
deleted minutes later (forget.py): the browser keeps it.

    python -m miai.riichi.web --data DATA --models MODELS --port 8040 --origin https://miai.example.com
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil

import uvicorn

from miai.riichi.local.__main__ import application
from miai.riichi.local.packages import installed
from miai.riichi.local.records import LocalSender
from miai.riichi.majsoul import Reader
from miai.riichi.review_store import review_stores
from miai.riichi.web.allowances import WebAdmission
from miai.riichi.web.forget import KEEP_SECONDS, Forgetting, Seal, install_copies
from miai.riichi.web.gate import Gate, MAX_BODY
from miai.server.file_io import file_lock
from miai.server.main import install_lifespan, served
from miai.server.revision import running_commit

# What one visitor may have in a rolling day (allowances.py).
REVIEWS, EDITS = 40, 200
# New work is refused rather than fill the machine's disk.
FREE_DISK_BYTES = 10 << 30


class SilentSender(LocalSender):
    """Requests carry players' names and records. None of them is written down."""

    def transmit(self, parts: list[bytes]) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument('--data', type = Path, required = True)
    parser.add_argument('--models', type = Path, required = True)
    parser.add_argument('--port', type = int, required = True)
    parser.add_argument('--origin', required = True)
    parser.add_argument('--majsoul', type = Path, help = 'the socket of the Mahjong Soul window (majsoul_window.py)')
    args = parser.parse_args()
    args.data.mkdir(parents = True, exist_ok = True)
    majsoul = None if args.majsoul is None else Reader(args.majsoul)
    with (args.data / 'viewer.lock').open('ab') as lock:
        file_lock(lock.fileno(), wait = False)
        config = dict(installed(args.data.resolve(), args.models.resolve()), review_keep_days = KEEP_SECONDS / 86400,
                      majsoul_links = majsoul is not None, faults_dir = None)  # a fault's evidence would be the game that met it
        with application(config, SilentSender(), None,
                         admit = lambda database: WebAdmission(database, reviews = REVIEWS, edits = EDITS)) as server:
            server.app.state.served_commit = running_commit()
            server.app.state.majsoul = majsoul
            install_copies(server.app, Seal(args.data / 'seal.key'), review_stores(config)['riichi.prepared.v4'])
            install_lifespan(server)
            with Forgetting(config):
                gate = Gate(served(server.app), origin = args.origin,
                            room = lambda: shutil.disk_usage(args.data).free > FREE_DISK_BYTES,
                            arrival = majsoul.expect if majsoul is not None else lambda: None)
                uvicorn.run(gate, host = '127.0.0.1', port = args.port,
                            lifespan = 'on', access_log = False, proxy_headers = False, server_header = False,
                            ws_max_size = MAX_BODY, limit_concurrency = 200, timeout_keep_alive = 30)


if __name__ == '__main__':
    main()
