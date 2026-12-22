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
"""Riichi's job classes, shared by its publishers and execution handlers."""

from miai.riichi.review_requests import EDITED, MAJSOUL, PASTED, TABLE, TENHOU
from miai.riichi.messages import Kind


def classify(kind: Kind, source: str | None) -> str:
    if kind == Kind.SEAT:
        return 'seat'
    if kind in (Kind.TABLE, "riichi.table.resume"):
        return 'table'
    if kind in (Kind.EDIT_REVIEW, Kind.EDIT_CHECK) or kind == Kind.PREPARE and source == EDITED:
        return "edit"
    if kind == Kind.SIMULATION:
        return "simulate"
    if kind in (Kind.REVIEW, Kind.PREPARE):
        if source == TABLE:
            return "table_review"
        if source in (PASTED, TENHOU, MAJSOUL):
            return "review"
        raise ValueError(f"Unknown Riichi review source: {source!r}")
    if kind == Kind.FETCH:
        if source == TENHOU:
            return "fetch_tenhou"
        if source == MAJSOUL:
            return "fetch_majsoul"
        raise ValueError(f"Unknown Riichi fetch source: {source!r}")
    raise ValueError("Capacity probes are not jobs.")
