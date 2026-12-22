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
"""An imported settlement can be displayed without computing its score."""

from copy import deepcopy
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from miai.riichi.action_examples import sanma_record
from miai.riichi.review_requests import recorded_fields
from miai.riichi.server.review_logs import install_review_logs
from riichi_runtime.game.tenhou6 import read_tenhou6


def test_comparison_keeps_yaku_without_han() -> None:
    log = sanma_record()
    log["rule"] = dict(disp = "三南喰赤", aka51 = 0, aka52 = 1, aka53 = 1)
    log["log"][0][-1][2][4:] = ["門前清自摸和", "嶺上開花", "ドラ"]
    game = read_tenhou6(log)

    def payload(review_id: str, *, now: float) -> dict:
        assert (review_id, now) == ("example", 1)
        return dict(events = game.events, results = [hand[-1] for hand in log["log"]], seat = 0, mode = "balanced")

    app = FastAPI()
    app.state.gateway = SimpleNamespace(reviews = SimpleNamespace(payload = payload), clock = lambda: 1)
    install_review_logs(app)
    with TestClient(app) as client:
        response = client.get("/api/review-logs/example")
    assert response.status_code == 200, response.text
    exported = response.json()["log"]
    assert exported["log"] == log["log"]
    assert exported["rule"] == log["rule"]
    assert read_tenhou6(exported).events == game.events


def test_recorded_fields_preserve_an_exporters_original_deal_and_flat_result() -> None:
    source = sanma_record()
    expected = read_tenhou6(source)
    hand, = source["log"]
    hand[4].append(hand[5].pop(0))
    hand[-1:] = hand[-1]
    before = deepcopy(source)
    game = read_tenhou6(recorded_fields(source))
    assert source == before and game.events == expected.events
    assert not game.issues and any(note["kind"] == "deal_14" for note in game.notes)


def test_recorded_fields_keep_the_payment_and_unknown_ending_on_partial_import() -> None:
    source = sanma_record()
    hand, = source["log"]
    hand[-1] = ["  Exhaustive   DRAW ", [0, 0, 0, 0]]
    assert recorded_fields(source)["log"][0][-1] == ["流局", [0, 0, 0, 0]]
    hand[-1] = ["?"]
    assert recorded_fields(source) == source
    hand.pop()
    assert recorded_fields(source) == source
