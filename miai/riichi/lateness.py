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
"""Count table delays and bot response times in fixed buckets for each game and process."""

from __future__ import annotations

from bisect import bisect_left

# Each bucket holds the times up to its edge, in ms; the last holds everything past the largest edge.
EDGES_MS = (50, 100, 250, 500, 1000, 2000, 4000, 8000)


class Histogram:
    def __init__(self) -> None:
        self.counts = [0] * (len(EDGES_MS) + 1)
        self.max_ms = 0.0

    @property
    def total(self) -> int:
        return sum(self.counts)

    def note(self, seconds: float) -> None:
        ms = max(0.0, seconds * 1000.0)
        self.counts[bisect_left(EDGES_MS, ms)] += 1
        self.max_ms = max(self.max_ms, ms)

    def snapshot(self) -> dict:
        return dict(edges_ms = list(EDGES_MS), counts = list(self.counts), max_ms = round(self.max_ms, 1))


__all__ = ["EDGES_MS", "Histogram"]
