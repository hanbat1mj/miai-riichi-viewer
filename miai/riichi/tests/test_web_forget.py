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
"""What the public web edition hands out, forgets and takes back (miai/riichi/web/forget.py)."""

from __future__ import annotations

import json
import time

from miai.riichi.local import packages
from miai.riichi.review_store import review_stores
from miai.riichi.tests.test_local_viewer import finished_review, local_page, viewer_server  # noqa: F401 - fixtures
from miai.riichi.web.forget import SWEEP_SECONDS, Forgetting, Seal, install_copies
from miai.riichi.worker.warmup import SAMPLES


def kept(directory, *texts):
    """The files under ``directory`` holding any of ``texts`` as they are or gzipped."""
    import gzip

    found = []
    for path in directory.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            data += gzip.decompress(data) if data[:2] == b"\x1f\x8b" else b""
            if any(text.encode() in data for text in texts):
                found.append(path.relative_to(directory).as_posix())
    return found


def test_a_review_is_forgotten_and_comes_back_from_its_copy(local_page, tmp_path):  # noqa: F811 - the fixture
    config = packages.settings(tmp_path, tmp_path / "models", "2612")
    store = review_stores(config)["riichi.prepared.v4"]
    log = json.loads(SAMPLES[1].read_text())
    log["log"], log["name"] = log["log"][:1], ["Qwertyuiop", "B", "C", "D"]
    with local_page() as page:
        install_copies(page.app, Seal(tmp_path / "seal.key"), store)
        route, review = finished_review(page, page.post("/api/reviews", json = dict(log = log, seat = 0, mode = "balanced")))
        copy = page.get(route + "/copy").content
        assert kept(tmp_path / "library", "Qwertyuiop")

        forgetting = Forgetting(config)
        forgetting.sweep(time.time())
        assert page.get(route).status_code == 200
        forgetting.sweep(time.time() + forgetting.keep + SWEEP_SECONDS + 1)
        assert page.get(route).status_code == 404 and page.get(route + "/copy").status_code == 404
        assert not kept(tmp_path / "library", "Qwertyuiop")

        branch = dict(at = review["decisions"][0]["at"] + 1, belief = "recorded-wall")
        assert page.post(route + "/simulate", json = branch).status_code == 404
        changed = copy[:-1] + bytes([copy[-1] ^ 1])
        assert page.post(route + "/copy", content = changed).status_code == 404
        assert page.post(f"/api/reviews/{'0' * 20}/copy", content = copy).status_code == 404
        assert page.post(route + "/copy", content = copy).status_code == 204
        assert page.get(route).json()["review"] == review
        finished_review(page, page.post(route + "/simulate", json = branch))
        # Asked again after it was forgotten, it is made again under the same id.
        forgetting.sweep(time.time() + forgetting.keep + SWEEP_SECONDS + 1)
        again, _ = finished_review(page, page.post("/api/reviews", json = dict(log = log, seat = 0, mode = "balanced")))
        assert again == route
        forgetting.jobs.close()


def test_answers_of_commands_are_forgotten(local_page, tmp_path):  # noqa: F811 - the fixture
    config = packages.settings(tmp_path, tmp_path / "models", "2612")
    with local_page() as page:
        commands = page.app.state.gateway.commands
        commands.finish("fetch:one", dict(log = "Qwertyuiop"))
        forgetting = Forgetting(config)
        now = time.time()
        forgetting.sweep(now)
        assert commands.result("fetch:one") is not None
        forgetting.sweep(now + forgetting.keep + 1)
        assert commands.result("fetch:one") is None
        assert not kept(tmp_path / "library", "Qwertyuiop")
        forgetting.jobs.close()
