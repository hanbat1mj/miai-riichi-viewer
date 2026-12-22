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
"""Admission for a local Viewer sharing its in-memory caches across calls."""

from miai.server.seats.pool import (
    CACHE_HOLD_SECONDS, CACHE_IDLE_SECONDS, EVICTION_ORDER, GC_SECONDS, IDLE_SECONDS, ORIGINS, PLAYER_DESCRIPTION,
    CacheEntry, CachePriority, ReservedPool, SeatLimits, SeatStorageFull, external_capacity, seat_capacity, seat_limits,
)


class SeatAdmission(ReservedPool):
    def _reclaim_external(self, origin: str, new_seat: bool, excess: int) -> bool:
        # An Action call can take another Action player's cache only after that player has rested.
        return origin != "external"
