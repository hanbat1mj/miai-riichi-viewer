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
"""Review payloads, presentation and durable publication, without an inference import."""

from __future__ import annotations

from contextlib import AbstractContextManager, contextmanager
import gzip
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable, Iterator, Sequence

from pydantic import TypeAdapter

from miai.server.file_io import file_lock as lock_descriptor, publish
from miai.riichi.messages import REVIEW_QUEUES
from miai.riichi.wire import Review
from miai.server.broker.jobs import JobTable

FORMAT = 4
SHOWN_CLASSES = 18
SHOWN_STEP = 50
SHOWN_DIGITS = 5
REVIEW_ID = re.compile(r"[0-9a-f]{20}")
SHOWN_REVIEW: TypeAdapter[Review] = TypeAdapter(Review)


def quantized(values: Sequence[float], length: int) -> list[int]:
    """Probabilities in fixed wire units; inconsistent model output fails before a file is replaced."""

    if len(values) != length or any(not math.isfinite(v) or not 0 <= v <= 1 for v in values):
        raise ValueError(f"Expected {length} finite probabilities in [0, 1].")
    return [round(float(value) * 10000) for value in values]


def quantized_seats(players: int, seats: Sequence[Sequence[float]]) -> list[list[int]]:
    if len(seats) != players - 1:
        raise ValueError("Held-tile analysis needs one entry per opponent.")
    return [quantized(values, 6) for values in seats]


def checked_miai_seats(players: int, seats: list[int]) -> list[int]:
    """Miai's absolute seats, once each, in the log's seat order. Names carry no identity."""

    if (not isinstance(seats, list) or any(type(seat) is not int or seat not in range(players) for seat in seats)
            or seats != sorted(set(seats))):
        raise ValueError("miai_seats must be an ordered list of distinct seats in the game.")
    return list(seats)


def write_payload(path: Path, payload: dict, *, mtime_ns: int | None = None) -> None:
    """Write completely, then replace atomically, leaving any old review intact if writing fails."""

    with tempfile.NamedTemporaryFile(dir = path.parent, prefix = path.name, suffix = ".partial", delete = False) as handle:
        partial = Path(handle.name)
    try:
        with gzip.open(partial, "wt", encoding = "utf-8") as handle:
            json.dump(payload, handle, ensure_ascii = False, separators = (",", ":"), allow_nan = False)
        with partial.open("rb+") as handle:
            os.fsync(handle.fileno())
        if mtime_ns is not None:
            os.utime(partial, ns = (mtime_ns, mtime_ns))
        publish(partial, path)
    finally:
        partial.unlink(missing_ok = True)


def write_review(path: Path, payload: dict, *, mtime_ns: int | None = None) -> None:
    """Write a review pages will read. What they read of it (``shown``) is checked against its declared ``Review`` here,
    once, before the file is replaced: serving it never checks it again."""

    checked_miai_seats(len(payload["names"]), payload["miai_seats"])
    SHOWN_REVIEW.validate_python(shown(payload))
    write_payload(path, payload, mtime_ns = mtime_ns)


def read_payload(path: Path) -> dict:
    """The stored review reader, including the required identity field."""

    with gzip.open(path, "rt", encoding = "utf-8") as handle:
        payload = json.load(handle)
    checked_miai_seats(len(payload["names"]), payload["miai_seats"])
    return payload


@contextmanager
def locked_archive(directory: Path) -> Iterator[None]:
    """Serialize every payload/index writer with publication and sweeping: the store's owners/.lock."""

    lock = directory / "owners" / ".lock"
    lock.parent.mkdir(exist_ok = True)
    with file_lock(lock):
        yield


def index_entry(line: str) -> dict:
    """Every analysis, including scripts and edits, records its table size."""
    entry = json.loads(line)
    if "players" not in entry:
        raise KeyError("players")
    return entry


def write_index(path: Path, entries: Iterable[dict]) -> None:
    """Replace the complete index under the archive lock, without a partially visible line."""

    with tempfile.NamedTemporaryFile(mode = "w", encoding = "utf-8", dir = path.parent,
                                    prefix = path.name, suffix = ".partial", delete = False) as handle:
        partial = Path(handle.name)
        try:
            for entry in entries:
                handle.write(json.dumps(entry, separators = (",", ":"), allow_nan = False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(partial, path)
        finally:
            partial.unlink(missing_ok = True)


def coarse(value: int) -> int:
    """A stored figure as the page gets it: what a bar can show."""

    return round(value / SHOWN_STEP) * SHOWN_STEP


def shown(payload: dict) -> dict:
    """What the page reads of a stored review: the chances and classes it draws, at the precision it draws them, and its
    mode's place points for the game-end frame. The store keeps all."""

    def drawn(*, event: dict, p: float, classes: list[int], reward: int | None) -> dict:
        return dict(event = event, p = round(p, SHOWN_DIGITS),
                    classes = [coarse(value) for value in classes[:SHOWN_CLASSES]],
                    reward = reward)

    page = dict(
        payload,
        place_points = payload["place_points"],
        points_per_pt = payload["points_per_pt"],
        summary = dict(payload["summary"], agreement = agreement(payload["decisions"])),
        decisions = [dict(decision, options = [drawn(**option) for option in decision["options"]],
                          speculative_discards = [drawn(**option) for option in decision["speculative_discards"]])
                     for decision in payload["decisions"]],
        tiles = [dict(frame, tiles = [dict(tile, seats = [[coarse(value) for value in seat] for seat in tile["seats"]])
                                      for tile in frame["tiles"]]) for frame in payload["tiles"]],
    )
    if "branch" in payload:
        page["branch"] = {key: payload["branch"][key] for key in ("review", "at", "belief", "sources")}
    return page


def closeness(probabilities: Sequence[float], played: int) -> float:
    """How near a played move is to Miai's own: its chance against the likeliest option's, 1 where they are the
    same move. A review's agreement is the sum over its judged decisions, so a move Miai nearly made counts
    nearly whole and one it would never make counts for nothing."""

    return probabilities[played] / max(probabilities)


def agreement(decisions: list[dict]) -> float:
    """A stored review's agreement: its judged decisions' closeness, from the probabilities they were judged on. Derived
    wherever it is read (the page, the index), never stored, so every stored review has it."""

    return round(sum(closeness([option["p"] for option in decision["options"]], decision["played"])
                     for decision in decisions if decision["matched"] is not None), 4)


class CompletedReview:
    """The index record, built from durable job metadata and its stored payload."""

    @staticmethod
    def indexed(row: dict, payload: dict) -> dict:
        summary = payload["summary"]
        seat = payload["seat"]
        return dict(t = round(row["finished_at"], 1), id = row["id"], seat = seat, players = len(payload["names"]),
                    player = payload["names"][seat], mode = payload["mode"], source = row["source"],
                    client = row["client"], seconds = None if row["seconds"] is None else round(row["seconds"], 2),
                    events = len(payload["events"]), decisions = summary["decisions"], matched = summary["matched"],
                    agreement = agreement(payload["decisions"]), bad = summary["bad"])


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        lock_descriptor(descriptor)
        yield
    finally:
        os.close(descriptor)


class ReviewStore:
    """One payload/index format shared by the backend, review workers and gateway."""

    def __init__(self, directory: Path, *, keep_days: float, index_days: float) -> None:
        if keep_days <= 0 or index_days <= 0:
            raise ValueError("Reviews and their index are kept a positive time.")
        self.directory = directory
        directory.mkdir(parents = True, exist_ok = True)
        self.index = directory / "index.jsonl"
        self.lock = directory / "owners" / ".lock"
        self.lock.parent.mkdir(exist_ok = True)
        self.keep_seconds, self.index_seconds = keep_days * 86400, index_days * 86400
        self._known_revision: tuple[int, int, int, int] | None = None
        self._known: set[str] = set()

    def _index_revision(self) -> tuple[int, int, int, int] | None:
        try:
            info = self.index.stat()
        except FileNotFoundError:
            return None
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    def path(self, id: str) -> Path:
        if REVIEW_ID.fullmatch(id) is None:
            raise ValueError("A stored review id must be 20 hexadecimal characters.")
        return self.directory / f"{id}.v{FORMAT}.json.gz"

    def stored(self, id: str) -> dict | None:
        path = self.path(id)
        if not path.is_file():
            return None
        return read_payload(path)

    def save(self, id: str, payload: dict) -> None:
        write_review(self.path(id), payload)

    def locked(self) -> AbstractContextManager[None]:
        return file_lock(self.lock)

    def append_index(self, entry: dict) -> None:
        """The caller holds owners/.lock through the row's indexed transition."""

        before = self._index_revision()
        line = (json.dumps(entry, separators = (",", ":"), allow_nan = False) + "\n").encode()
        descriptor = os.open(self.index, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            if os.write(descriptor, line) != len(line):
                raise OSError("A review index line was not completely written.")
            os.fsync(descriptor)
            after_stat = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        after = after_stat.st_dev, after_stat.st_ino, after_stat.st_size, after_stat.st_mtime_ns
        if self._known_revision is not None and before == self._known_revision:
            self._known.add(entry["id"])
            self._known_revision = after
        else:
            self._known_revision = None

    def known_ids(self) -> set[str]:
        revision = self._index_revision()
        if revision is None:
            self._known_revision, self._known = None, set()
            return set()
        if revision == self._known_revision:
            return set(self._known)
        ids = {index_entry(line)["id"] for line in self.index.read_text(encoding = "utf-8").splitlines() if line}
        self._known_revision, self._known = revision, ids
        return set(ids)

    def complete(self, jobs: JobTable, id: str, result: str, payload: dict | None, *,
                 finished_at: float, seconds: float | None, slow: bool) -> bool:
        """Commit one result pointer and index entry; the caller holds locked()."""
        row = jobs.get(id)
        if row is None:
            raise KeyError(id)
        if row['result'] is not None:
            return False
        stored = self.stored(result)
        if stored is None:
            if payload is None:
                raise FileNotFoundError(f'No result {result} to complete job {id}.')
            self.save(result, payload)
            stored = payload
        return self.finish(jobs, id, result, stored, finished_at = finished_at, seconds = seconds, slow = slow)

    def finish(self, jobs: JobTable, id: str, result: str, payload: dict, *,
               finished_at: float, seconds: float | None, slow: bool) -> bool:
        """Commit the first pointer/index using loaded data; the caller holds locked()."""
        row = jobs.get(id)
        if row is None or row['result'] is not None:
            return False
        won = jobs.done(id, result, now = finished_at, seconds = seconds, slow = slow, events = len(payload['events']))
        if result not in self.known_ids():
            indexed = dict(jobs.get(id), id = result)
            self.append_index(CompletedReview.indexed(indexed, payload))
        jobs.indexed(id)
        return won

    def publish(self, jobs: JobTable, id: str, result: str, payload: dict, *, finished_at: float,
                seconds: float, slow: bool) -> bool:
        with self.locked():
            return self.complete(jobs, id, result, payload, finished_at = finished_at, seconds = seconds, slow = slow)

    def repair(self, jobs: JobTable, queues: list[str]) -> int:
        """Redelivery repairs a missing pointer; startup repairs only missing index entries."""
        repaired = 0
        with self.locked():
            known = self.known_ids()
            for queue in queues:
                for row in jobs.unindexed(queue):
                    result = row['result']
                    payload = self.stored(result)
                    if payload is None:
                        raise FileNotFoundError(f'Completed job {row["id"]} has no result {result} to index.')
                    if result not in known:
                        self.append_index(CompletedReview.indexed(dict(row, id = result), payload))
                        known.add(result)
                    jobs.indexed(row['id'])
                    repaired += 1
        return repaired

    def sweep(self, jobs: JobTable, *, now: float) -> int:
        gone = 0
        with self.locked():
            for path in self.directory.glob(f"*.v{FORMAT}.json.gz"):
                if path.stat().st_mtime < now - self.keep_seconds:
                    jobs.evict(path.name.split('.')[0])
                    path.unlink()
                    gone += 1
            if self.index.is_file():
                entries = [index_entry(line) for line in self.index.read_text(encoding = "utf-8").splitlines() if line]
                kept = [entry for entry in entries if entry["t"] >= now - self.index_seconds]
                if len(kept) < len(entries):
                    write_index(self.index, kept)
                    self._known_revision = None
        return gone


def review_archive(config: dict) -> ReviewStore:
    keep = config["review_keep_days"]
    return ReviewStore(Path(config["review_dir"]), keep_days = keep, index_days = keep)


def review_stores(config: dict) -> dict[str, ReviewStore]:
    """The archive mapping shared by producers, workers and operator reads."""
    return dict.fromkeys((*REVIEW_QUEUES, "riichi.prepared.edit.v4"), review_archive(config))
