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
"""A visitor's day of reviews and editor analyses in the public web edition (miai/riichi/web/allowances.py)."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from miai.riichi.admission import Ask
from miai.riichi.web.allowances import DAY_SECONDS, NOBODY, WebAdmission
from miai.server.database import Database
from miai.server.errors import PlayerError


def asked(admission: WebAdmission, database: Database, visitor: str, ask: Ask, id: str) -> None:
    with database.write_transaction() as conn:
        admission.count_in(conn, visitor, ask, id, admission.limits[ask])


def test_a_visitor_has_a_day_of_each_service(tmp_path):
    database = Database(tmp_path / "game.sqlite3")
    now = [1000.0]
    admission = WebAdmission(database, reviews = 2, edits = 1, clock = lambda: now[0])
    asked(admission, database, "a", Ask.REVIEW, "r1")
    asked(admission, database, "a", Ask.REVIEW, "r1")  # asked again: nothing more
    asked(admission, database, "a", Ask.REVIEW, "r2")
    with pytest.raises(PlayerError) as refused:
        asked(admission, database, "a", Ask.REVIEW, "r3")
    assert refused.value.code == "review_limit"
    asked(admission, database, "a", Ask.EDIT, "e1")  # editor analyses are a day of their own
    asked(admission, database, "b", Ask.REVIEW, "r3")  # and every visitor has its own
    now[0] += DAY_SECONDS + 1
    asked(admission, database, "a", Ask.REVIEW, "r3")


def test_the_visitor_is_the_one_the_gate_names(tmp_path):
    admission = WebAdmission(Database(tmp_path / "game.sqlite3"), reviews = 1, edits = 1)
    named = Request({"type": "http", "headers": [(b"x-visitor", b"abc")]})
    assert admission.address(named) == "abc"
    assert admission.address(Request({"type": "http", "headers": []})) == NOBODY
