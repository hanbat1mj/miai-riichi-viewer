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
"""Durations of completed decisions, held in memory or committed with the seat outcome."""

from __future__ import annotations

import math
import sqlite3
import threading
import time
from collections import deque
from typing import Any, Optional

from miai.server.database import Database

# Recent samples kept for percentiles; totals cover the whole process life.
_DEFAULT_WINDOW = 2048
# Throughput is counted in one-minute buckets over this many trailing minutes,
# apart from the sample window, so it never saturates however busy it gets.
_RATE_MINUTES = 15


class LatencyWindow:
    """Bounded window of recent durations plus lifetime totals.

    ``record`` is called from inference worker threads, so every access
    goes through one lock. Percentiles come from the most recent
    ``capacity`` samples; ``count`` and ``mean_ms`` cover every sample
    since the process started.
    """

    def __init__(self, *, capacity: int = _DEFAULT_WINDOW) -> None:
        if capacity <= 0:
            raise ValueError("LatencyWindow capacity must be positive.")
        self._samples: deque[float] = deque(maxlen = int(capacity))
        # [minute, decisions] for the trailing _RATE_MINUTES minutes.
        self._minutes: deque[list[int]] = deque()
        self._lock = threading.Lock()
        self._count = 0
        self._total_seconds = 0.0

    def record(self, seconds: float) -> None:
        value = float(seconds)
        if not math.isfinite(value) or value < 0.0:
            raise ValueError(f"Latency sample must be a finite non-negative duration, got {seconds!r}.")
        minute = int(time.monotonic() // 60)
        with self._lock:
            self._samples.append(value)
            self._count += 1
            self._total_seconds += value
            if self._minutes and self._minutes[-1][0] == minute:
                self._minutes[-1][1] += 1
            else:
                self._minutes.append([minute, 1])
            while self._minutes[0][0] <= minute - _RATE_MINUTES:
                self._minutes.popleft()

    def snapshot(self) -> dict[str, Any]:
        minute = int(time.monotonic() // 60)
        with self._lock:
            durations = sorted(self._samples)
            count = self._count
            total = self._total_seconds
            recent = sum(n for at, n in self._minutes if at > minute - _RATE_MINUTES)
        return _latency(count, total, durations, recent)


class DecisionTimes:
    """One sample for each completed seat decision. The table worker only reads the latest window."""

    def __init__(self, database: Database) -> None:
        self.database = database
        with database.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS decision_times (
                seq INTEGER PRIMARY KEY, minute INTEGER NOT NULL, seconds REAL NOT NULL, total REAL NOT NULL)""")
            conn.execute("CREATE INDEX IF NOT EXISTS decision_minutes ON decision_times(minute)")

    @staticmethod
    def record_in(conn: sqlite3.Connection, seconds: float) -> None:
        # The decision result and its sample commit together. The append sequence is the lifetime count.
        conn.execute("""INSERT INTO decision_times (minute, seconds, total)
            VALUES (?, ?, ? + COALESCE((SELECT total FROM decision_times ORDER BY seq DESC LIMIT 1), 0))""",
            (int(time.time() // 60), seconds, seconds))

    def snapshot(self) -> dict[str, Any]:
        with self.database.read_transaction() as conn:
            rows = conn.execute("""SELECT seq, seconds, total FROM decision_times
                ORDER BY seq DESC LIMIT ?""", (_DEFAULT_WINDOW,)).fetchall()
            recent = conn.execute("SELECT COUNT(*) FROM decision_times WHERE minute > ?",
                                  (int(time.time() // 60) - _RATE_MINUTES,)).fetchone()[0]
        count, total = (rows[0]["seq"], rows[0]["total"]) if rows else (0, 0.)
        return _latency(count, total, sorted(row["seconds"] for row in rows), recent)


def _latency(count: int, total: float, durations: list[float], recent: int) -> dict[str, Any]:
    return {
        "count": count,
        "window": len(durations),
        "mean_ms": (1000.0 * total / count) if count else None,
        "p50_ms": _percentile_ms(durations, 0.50),
        "p90_ms": _percentile_ms(durations, 0.90),
        "p99_ms": _percentile_ms(durations, 0.99),
        "max_ms": (1000.0 * durations[-1]) if durations else None,
        "per_minute_15m": recent / _RATE_MINUTES,
    }


def _percentile_ms(sorted_seconds: list[float], q: float) -> Optional[float]:
    """Nearest-rank percentile of an ascending list, in milliseconds."""
    if not sorted_seconds:
        return None
    rank = max(1, math.ceil(q * len(sorted_seconds)))
    return 1000.0 * sorted_seconds[rank - 1]


__all__ = ["DecisionTimes", "LatencyWindow"]
