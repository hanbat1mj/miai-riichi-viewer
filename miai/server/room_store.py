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
"""One game’s live room state, event journal, authenticated submissions and per-player views.

A worker commits against the exact room instance and frame it read. Replay records
have a separate cursor. Views and command verdicts share a SQLite read snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Mapping

from miai.server.broker.commands import Commands, digest
from miai.server.broker.messages import Message, MessagePriority
from miai.server.broker.schemas import KindSchema, NO_SOURCE, Schemas
from miai.server.seats.messages import Resume
from miai.server.errors import PlayerError
from miai.server.database import Database

ROOM_STATES = ("active", "over", "closed")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS table_observations (
    game TEXT PRIMARY KEY,
    sampled_at REAL NOT NULL,
    snapshot_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rooms (
    code TEXT PRIMARY KEY,
    game TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('active', 'over', 'closed')),
    creation_id TEXT,
    meta_json TEXT NOT NULL,
    match_json TEXT NOT NULL,
    header_json TEXT NOT NULL,
    tokens_json TEXT NOT NULL,
    last_seq INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    idle_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS rooms_state_idle ON rooms (game, state, idle_at);
CREATE UNIQUE INDEX IF NOT EXISTS rooms_creation
    ON rooms (game, creation_id)
    WHERE creation_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS room_events (
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    decision_key TEXT,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (code, seq)
);
CREATE UNIQUE INDEX IF NOT EXISTS room_events_decision
    ON room_events (code, decision_key)
    WHERE decision_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS room_views (
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    seat TEXT NOT NULL,
    seq INTEGER NOT NULL,
    view_json TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (code, seat)
);

CREATE TABLE IF NOT EXISTS room_bindings (
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    participant BLOB NOT NULL,
    seat TEXT NOT NULL,
    revision INTEGER NOT NULL,
    decision_key TEXT,
    submission TEXT NOT NULL,
    refusal_json TEXT NOT NULL,
    PRIMARY KEY (code, participant)
);

CREATE TABLE IF NOT EXISTS room_inputs (
    submission TEXT PRIMARY KEY,
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    participant BLOB NOT NULL,
    seat TEXT NOT NULL,
    decision_key TEXT NOT NULL,
    action_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS room_inputs_code ON room_inputs(code);

CREATE TABLE IF NOT EXISTS room_clocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    board TEXT NOT NULL,
    due_at REAL NOT NULL,
    output INTEGER NOT NULL,
    UNIQUE (code, board)
);

CREATE TABLE IF NOT EXISTS room_clients (
    code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    seat TEXT NOT NULL,
    client TEXT NOT NULL,
    PRIMARY KEY (code, seat)
);
"""


class RoomChanged(RuntimeError):
    """The room was replaced or another transition won this frame."""


class DuplicateDecisionError(RuntimeError):
    """Raised when a room event repeats an already-committed ``decision_key``."""


class RoomExistsError(RuntimeError):
    """Raised when creating a room whose code is already present."""


class RoomCreationExistsError(RoomExistsError):
    """Raised when creating a room whose idempotent ``creation_id`` already exists."""

    def __init__(self, room: RoomRow) -> None:
        self.room = room
        super().__init__(f"Room creation {room.creation_id!r} already created room {room.code!r}.")


@dataclass(frozen = True)
class Revision:
    created: float
    seq: int


@dataclass(frozen = True)
class RoomRow:
    code: str
    game: str
    state: str
    meta: dict[str, Any]
    match: dict[str, Any]
    header: dict[str, Any]
    tokens: dict[str, str]
    last_seq: int
    created_at: float
    updated_at: float
    idle_at: float
    creation_id: str | None = None

    def scope(self, token: str, fields: tuple[str, ...]) -> str:
        """Fence an authenticated operation by room, participant and hand, never by a display revision."""
        hand = [self.meta[key] for key in fields]
        return digest(_encode_json([self.code, self.created_at, token, hand])).hex()

    @property
    def revision(self) -> Revision:
        return Revision(self.created_at, self.last_seq)


@dataclass(frozen = True)
class RoomEventInput:
    kind: str
    payload: Any
    decision_key: str | None = None


@dataclass(frozen = True)
class RoomEventRow:
    code: str
    seq: int
    decision_key: str | None
    kind: str
    payload: Any
    created_at: float


@dataclass(frozen = True)
class RoomSnapshot:
    room: RoomRow
    seat: str
    seq: int
    view: dict[str, Any]


@dataclass(frozen = True)
class Binding:
    seat: str
    revision: int
    decision_key: str | None
    submission: str
    refusal: dict | None


@dataclass(frozen = True)
class RoomMove:
    seat: str
    decision_key: str
    action: Any


def _encode_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii = False, allow_nan = False, separators = (",", ":"))


def _row_to_room(row: sqlite3.Row) -> RoomRow:
    return RoomRow(
        code = str(row["code"]),
        game = str(row["game"]),
        state = str(row["state"]),
        meta = json.loads(row["meta_json"]),
        match = json.loads(row["match_json"]),
        header = json.loads(row["header_json"]),
        tokens = json.loads(row["tokens_json"]),
        last_seq = int(row["last_seq"]),
        created_at = float(row["created_at"]),
        updated_at = float(row["updated_at"]),
        idle_at = float(row["idle_at"]),
        creation_id = None if row["creation_id"] is None else str(row["creation_id"]),
    )


def _row_to_event(row: sqlite3.Row) -> RoomEventRow:
    return RoomEventRow(
        code = str(row["code"]),
        seq = int(row["seq"]),
        decision_key = None if row["decision_key"] is None else str(row["decision_key"]),
        kind = str(row["kind"]),
        payload = json.loads(row["payload_json"]),
        created_at = float(row["created_at"]),
    )


class RoomStore:
    """Transactional SQLite store for one game's live rooms."""

    def __init__(
        self,
        path: Path | str,
        *,
        table_queue: str,
        decision_field: str,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.table_queue = table_queue
        game = table_queue.partition(".")[0]
        if not game:
            raise ValueError("RoomStore requires a non-empty game name.")
        self.game = game
        self.decision_field = decision_field
        self.clock = clock
        self.db = Database(Path(path))
        self.commands = Commands(self.db)
        self.resume_kind = game + '.table.resume'
        self.clock_schemas = Schemas({self.resume_kind: KindSchema(Resume, 'table', NO_SOURCE)})
        with self.db.connection() as conn:
            conn.executescript(_SCHEMA)

    def close(self) -> None:
        self.db.close()

    def record_observation(self, snapshot: dict) -> None:
        """The table worker publishes its latest timing report for all gateway processes."""
        with self.db.connection() as conn:
            conn.execute("""INSERT INTO table_observations (game, sampled_at, snapshot_json) VALUES (?, ?, ?)
                            ON CONFLICT(game) DO UPDATE SET sampled_at = excluded.sampled_at,
                                snapshot_json = excluded.snapshot_json""", (self.game, self.clock(), _encode_json(snapshot)))

    def observation(self) -> tuple[float, dict] | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT sampled_at, snapshot_json FROM table_observations WHERE game = ?", (self.game,)).fetchone()
            return None if row is None else (row["sampled_at"], json.loads(row["snapshot_json"]))

    def create(
        self,
        *,
        code: str,
        meta: Mapping[str, Any],
        match: Mapping[str, Any],
        header: Mapping[str, Any],
        tokens: Mapping[str, str],
        views: Mapping[str, Mapping[str, Any]] | None = None,
        events: list[RoomEventInput] | None = None,
        state: str = "active",
        created_at: float | None = None,
        creation: tuple[str, Callable[[RoomRow], dict]] | None = None,
        admit: Callable[[sqlite3.Connection], None] | None = None,
    ) -> RoomRow:
        if state not in ROOM_STATES:
            raise ValueError(f"Unsupported room state {state!r}.")
        now = float(self.clock() if created_at is None else created_at)
        event_list = list(events or ())
        creation_id = creation[0] if creation is not None else None
        last_seq = int(bool(views))
        with self.db.write_transaction() as conn:
            if creation_id is not None:
                existing = conn.execute(
                    "SELECT * FROM rooms WHERE game = ? AND creation_id = ?",
                    (self.game, creation_id),
                ).fetchone()
                if existing is not None:
                    raise RoomCreationExistsError(_row_to_room(existing))
                if self.commands.result_in(conn, creation_id) is not None:
                    raise DuplicateDecisionError("A completed room creation cannot be repeated after eviction.")
            if admit is not None:
                admit(conn)
            try:
                conn.execute(
                    """
                    INSERT INTO rooms (
                        code, game, state, creation_id, meta_json, match_json, header_json, tokens_json,
                        last_seq, created_at, updated_at, idle_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        code,
                        self.game,
                        state,
                        creation_id,
                        _encode_json(dict(meta)),
                        _encode_json(dict(match)),
                        _encode_json(dict(header)),
                        _encode_json(dict(tokens)),
                        last_seq,
                        now,
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as error:
                if creation_id is not None:
                    existing = conn.execute(
                        "SELECT * FROM rooms WHERE game = ? AND creation_id = ?",
                        (self.game, creation_id),
                    ).fetchone()
                    if existing is not None:
                        raise RoomCreationExistsError(_row_to_room(existing)) from error
                raise RoomExistsError(f"Room {code!r} already exists.") from error
            for seq, event in enumerate(event_list, start = 1):
                self._insert_event(conn, code, seq, event, now)
            for seat, view in (views or {}).items():
                conn.execute(
                    """
                    INSERT INTO room_views (code, seat, seq, view_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (code, str(seat), last_seq, _encode_json(dict(view)), now),
                )
            row = conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
            assert row is not None
            room = _row_to_room(row)
            self._project(conn, room, {}, views or {}, None)
            if views and room.state == "active":
                self._wake_in(conn, code, room.created_at, now, board = "")
            if creation is not None:
                id, answer = creation
                self.commands.finish_in(conn, id, answer(room))
            return room

    def _wake_in(
        self, conn: sqlite3.Connection, code: str, created: float, due_at: float, *, board: str,
    ) -> int:
        """Replace the room's scheduled continuation in the transaction that needs it.

        The clock number fences a late timer, including a wake for another use of
        this public code. Its message is safe to redeliver after any commit.
        """
        generation = conn.execute(
            "INSERT OR REPLACE INTO room_clocks(code, board, due_at, output) VALUES (?, ?, ?, 0)", (code, board, due_at),
        ).lastrowid
        key = digest(_encode_json([self.game, code, created, generation])).hex()[:32]
        body = Resume(code = code, created = created, lane = "mimic" if board else "clock",
                      hand = board or str(generation), decision = key)
        trace = f"{created:014.3f}-{key}"
        message = Message("clock:" + key, trace, self.clock(), self.resume_kind, body, schemas = self.clock_schemas)
        output = self.commands.outbox.stage_in(
            conn, "table", self.table_queue, message,
            priority = MessagePriority.NORMAL if board else MessagePriority.HIGH, due_at = due_at,
        )
        conn.execute("UPDATE room_clocks SET output = ? WHERE id = ?", (output, generation))
        return output

    def wake(self, code: str, revision: Revision, due_at: float, *, board: str = "") -> int:
        with self.db.write_transaction() as conn:
            self._check(conn, code, revision)
            return self._wake_in(conn, code, revision.created, due_at, board = board)

    def renew_notice(self, message: Message, *, priority: MessagePriority, due_at: float) -> int | None:
        """Give a spent delivery a fresh outbox row, preserving its original turn and clock generation."""
        body = message.body
        with self.db.write_transaction() as conn:
            if self.commands.result_in(conn, message.message_id) is not None:
                return None
            output = self.commands.outbox.replace_in(conn, "table", self.table_queue, message,
                                                      priority = priority, due_at = due_at)
            if body.lane == "clock":
                conn.execute("UPDATE room_clocks SET output = ?, due_at = ? WHERE code = ? AND id = ?",
                             (output, due_at, body.code, int(body.hand)))
            return output

    def alarm(self, code: str) -> sqlite3.Row | None:
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM room_clocks WHERE code = ? AND board = ''", (code,)).fetchone()

    def dismiss(self, body: Resume) -> None:
        with self.db.write_transaction() as conn:
            conn.execute("DELETE FROM room_clocks WHERE code = ? AND id = ?", (body.code, int(body.hand)))

    def get(self, code: str) -> RoomRow | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM rooms WHERE code = ? AND game = ?",
                (code, self.game),
            ).fetchone()
            return None if row is None else _row_to_room(row)

    def active(self, code: str) -> RoomRow:
        room = self.get(code)
        if room is None or room.state == "closed":
            raise PlayerError("room_not_found", f"Room {code!r} not found.")
        return room

    def get_by_creation_id(self, creation_id: str) -> RoomRow | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM rooms WHERE game = ? AND creation_id = ?",
                (self.game, creation_id),
            ).fetchone()
            return None if row is None else _row_to_room(row)

    def touch(self, code: str, token: str, *, client: str | None = None) -> str | None:
        """Authenticate, record first hello and refresh activity in one transaction."""
        with self.db.write_transaction() as conn:
            row = conn.execute(
                "SELECT tokens_json FROM rooms WHERE code = ? AND game = ? AND state != 'closed'",
                (code, self.game),
            ).fetchone()
            if row is None:
                return None
            seat = json.loads(row["tokens_json"]).get(token)
            if seat is None:
                return None
            now = float(self.clock())
            conn.execute("UPDATE rooms SET idle_at = ? WHERE code = ?", (now, code))
            if client is not None:
                conn.execute(
                    """INSERT INTO room_clients (code, seat, client) VALUES (?, ?, ?)
                       ON CONFLICT (code, seat) DO UPDATE SET client = excluded.client
                       WHERE room_clients.client != 'script'""", (code, seat, client),
                )
            return seat

    def _binding(self, conn: sqlite3.Connection, code: str, participant: bytes) -> Binding | None:
        """A command verdict is part of its participant's projection in the same read snapshot.

        A refusal leaves this decision open with a new operation ID. The next write carries
        that ID forward, so a correction never depends on the old connection or its notices.
        """
        row = conn.execute(
            "SELECT * FROM room_bindings WHERE code = ? AND participant = ?", (code, participant),
        ).fetchone()
        if row is None:
            return None
        binding = Binding(row["seat"], row["revision"], row["decision_key"], row["submission"],
                          json.loads(row["refusal_json"]))
        if not binding.submission:
            return binding
        answer = self.commands.result_in(conn, binding.submission)
        if answer is None:
            return binding
        if "failure" not in answer and "unavailable" not in answer:
            return replace(binding, submission = "", refusal = None, revision = binding.revision + 1)
        error = answer.get("failure", {})
        refusal = dict(type = "error", code = error["code"] if "message" in error else "move_failed",
                       message = error.get("message", "The server could not take that move."), params = {},
                       decision_key = binding.decision_key, submission = binding.submission)
        return replace(binding, revision = binding.revision + 1, refusal = refusal,
                       submission = digest(binding.submission).hex())

    @staticmethod
    def _bind(conn: sqlite3.Connection, code: str, participant: bytes, binding: Binding) -> None:
        conn.execute(
            """INSERT OR REPLACE INTO room_bindings
               (code, participant, seat, revision, decision_key, submission, refusal_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (code, participant, binding.seat, binding.revision, binding.decision_key,
             binding.submission, _encode_json(binding.refusal)),
        )

    def _project(
        self, conn: sqlite3.Connection, room: RoomRow, previous: Mapping[str, dict],
        views: Mapping[str, Mapping[str, Any]], old: RoomRow | None,
    ) -> None:
        if old is not None:
            for token in old.tokens.keys() - room.tokens.keys():
                conn.execute("DELETE FROM room_bindings WHERE code = ? AND participant = ?", (room.code, digest(token)))
        for token, seat in room.tokens.items():
            participant = digest(token)
            before = self._binding(conn, room.code, participant)
            view = views.get(seat)
            decision = None if view is None or self.decision_field not in view else str(view[self.decision_field])
            if before is not None and before.seat == seat and before.decision_key == decision:
                if old.meta == room.meta and old.match == room.match and previous.get(seat) == view:
                    continue
                binding = replace(before, revision = before.revision + 1)
            else:
                revision = 1 if before is None else before.revision + 1
                identity = [room.game, room.code, room.creation_id, room.created_at, token, seat, decision, revision]
                submission = "" if decision is None else digest(_encode_json(identity)).hex()
                binding = Binding(seat, revision, decision, submission, None)
            self._bind(conn, room.code, participant, binding)

    def projection(self, code: str, token: str) -> tuple[Binding, dict] | None:
        """Return only the participant's authorized frame, including any private verdict."""
        with self.db.read_transaction() as conn:
            room = conn.execute(
                """SELECT meta_json, match_json FROM rooms WHERE code = ? AND game = ? AND state != 'closed'""",
                (code, self.game),
            ).fetchone()
            if room is None:
                return None
            binding = self._binding(conn, code, digest(token))
            if binding is None:
                return None
            row = conn.execute("SELECT view_json FROM room_views WHERE code = ? AND seat = ?",
                               (code, binding.seat)).fetchone()
            message = dict(type = "room", ready = False, your_seat = binding.seat, room = json.loads(room["meta_json"]),
                           revision = binding.revision, submission = binding.submission, refusal = binding.refusal)
            if row is not None:
                message.update(type = "state", ready = True, view = json.loads(row["view_json"]),
                               match = json.loads(room["match_json"]))
            return binding, message

    def stage_move(
        self, queue: str, message: Message, *, token: str, seat: str, decision_key: str, action: Any,
    ) -> int | None:
        """Admit at most one input for this slot, together with a payload-free wake-up."""
        code, submission = message.body.args.code, message.message_id
        with self.db.write_transaction() as conn:
            participant = digest(token)
            binding = self._binding(conn, code, participant)
            room = conn.execute("SELECT state FROM rooms WHERE code = ? AND game = ?", (code, self.game)).fetchone()
            if binding is None or room is None or room["state"] == "closed":
                raise PlayerError("room_not_found", "This room is no longer available.")
            if (binding.seat, binding.decision_key, binding.submission) != (seat, decision_key, submission) or not submission:
                # A reconnect may read the pending frame just before the original move commits.
                # Only an exact retry of that participant's successful move is already satisfied.
                previous = conn.execute(
                    """SELECT action_json FROM room_inputs
                       WHERE submission = ? AND code = ? AND participant = ? AND seat = ? AND decision_key = ?""",
                    (submission, code, participant, seat, decision_key),
                ).fetchone()
                if previous is not None and json.loads(previous[0]) == action:
                    result = self.commands.result_in(conn, submission)
                    if result is not None and "failure" not in result and "unavailable" not in result:
                        return None
                raise PlayerError("move_stale", "That move answers an earlier decision.")
            self._bind(conn, code, participant, binding)
            inserted = conn.execute(
                """INSERT INTO room_inputs (submission, code, participant, seat, decision_key, action_json)
                   VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(submission) DO NOTHING""",
                (submission, code, participant, seat, decision_key, _encode_json(action)),
            )
            if not inserted.rowcount:
                return None
            return self.commands.outbox.stage_in(conn, "edge", queue, message, priority = MessagePriority.HIGH,
                                                 due_at = message.enqueued_at)

    def invalid_move(self, submission: str) -> str | None:
        """Settle an unreadable delivery only for the participant's current authenticated input."""
        with self.db.write_transaction() as conn:
            row = conn.execute("""SELECT code FROM room_inputs JOIN room_bindings USING(code, participant, submission)
                                  WHERE submission = ?""", (submission,)).fetchone()
            if row is None:
                return None
            self.commands.finish_in(conn, submission, dict(failure = dict(code = "move_failed")))
            return row["code"]

    def move(self, code: str, submission: str) -> RoomMove:
        with self.db.read_transaction() as conn:
            row = conn.execute(
                """SELECT b.seat, b.decision_key, i.action_json FROM room_inputs i
                   JOIN room_bindings b USING(code, submission) JOIN rooms r USING(code)
                   WHERE i.code = ? AND i.submission = ? AND r.game = ? AND r.state != 'closed'""",
                (code, submission, self.game),
            ).fetchone()
            if row is None:
                raise PlayerError("move_stale", "That move answers an earlier decision.")
            return RoomMove(row["seat"], row["decision_key"], json.loads(row["action_json"]))

    def authenticate(self, code: str, token: str) -> tuple[RoomRow, str] | None:
        room = self.get(code)
        if room is None:
            return None
        seat = room.tokens.get(token)
        if seat is None:
            return None
        return room, seat

    def read_state(self, code: str, seat: str) -> RoomSnapshot | None:
        with self.db.read_transaction() as conn:
            room_row = conn.execute(
                "SELECT * FROM rooms WHERE code = ? AND game = ? AND state != 'closed'",
                (code, self.game),
            ).fetchone()
            if room_row is None:
                return None
            view_row = conn.execute(
                "SELECT seq, view_json FROM room_views WHERE code = ? AND seat = ?",
                (code, str(seat)),
            ).fetchone()
            if view_row is None:
                return None
            return RoomSnapshot(
                room = _row_to_room(room_row),
                seat = str(seat),
                seq = int(view_row["seq"]),
                view = json.loads(view_row["view_json"]),
            )

    def read_state_for_token(self, code: str, token: str) -> tuple[RoomRow, str, RoomSnapshot | None] | None:
        """Atomically resolve a player token's current seat (which may rotate across hands) and its latest view."""
        with self.db.read_transaction() as conn:
            room_row = conn.execute(
                "SELECT * FROM rooms WHERE code = ? AND game = ? AND state != 'closed'",
                (code, self.game),
            ).fetchone()
            if room_row is None:
                return None
            room = _row_to_room(room_row)
            seat = room.tokens.get(token)
            if seat is None:
                return None
            view_row = conn.execute(
                "SELECT seq, view_json FROM room_views WHERE code = ? AND seat = ?",
                (code, str(seat)),
            ).fetchone()
            snapshot = None if view_row is None else RoomSnapshot(
                room = room,
                seat = str(seat),
                seq = int(view_row["seq"]),
                view = json.loads(view_row["view_json"]),
            )
            return room, str(seat), snapshot

    def list_rooms(self, *, states: tuple[str, ...] = ("active", "over")) -> list[RoomRow]:
        placeholders = ",".join("?" for _ in states)
        with self.db.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM rooms WHERE game = ? AND state IN ({placeholders}) ORDER BY created_at, code",
                (self.game, *states),
            ).fetchall()
            return [_row_to_room(row) for row in rows]

    @staticmethod
    def creations_in(conn: sqlite3.Connection, *, game: str, states: tuple[str, ...]) -> dict[str, tuple[str | None, dict, float]]:
        has_table = (
            conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'rooms'").fetchone()
            is not None
        )
        if not has_table:
            return {}
        placeholders = ",".join("?" for _ in states)
        rows = conn.execute(f"SELECT code, creation_id, meta_json, created_at FROM rooms WHERE game = ? AND state IN ({placeholders})",
                            (game, *states))
        return {row[0]: (row[1], json.loads(row[2]), row[3]) for row in rows}

    @staticmethod
    def events_of_kind_in(conn: sqlite3.Connection, *, game: str, kind: str) -> list[tuple[str, dict]]:
        rows = conn.execute("""SELECT e.code, e.payload_json FROM room_events e JOIN rooms r ON r.code = e.code
                               WHERE r.game = ? AND e.kind = ? AND r.state IN ('active', 'closed')""", (game, kind))
        return [(code, json.loads(payload)) for code, payload in rows]

    def count_active(self) -> int:
        with self.db.connection() as conn:
            return len(self.creations_in(conn, game = self.game, states = ("active",)))

    def events(self, code: str, *, after_seq: int = 0, revision: Revision | None = None) -> list[RoomEventRow]:
        with self.db.read_transaction() as conn:
            if revision is not None:
                self._check(conn, code, revision)
            rows = conn.execute(
                """
                SELECT e.*
                FROM room_events e
                JOIN rooms r ON r.code = e.code
                WHERE e.code = ? AND r.game = ? AND e.seq > ?
                ORDER BY e.seq
                """,
                (code, self.game, int(after_seq)),
            ).fetchall()
            return [_row_to_event(row) for row in rows]

    def _check(self, conn: sqlite3.Connection, code: str, revision: Revision) -> sqlite3.Row:
        row = conn.execute(
            """SELECT * FROM rooms WHERE game = ? AND code = ? AND created_at = ?
               AND last_seq = ? AND state != 'closed'""",
            (self.game, code, revision.created, revision.seq),
        ).fetchone()
        if row is None:
            raise RoomChanged(f"Room {code!r} no longer has the requested revision.")
        return row

    @staticmethod
    def _cursor(conn: sqlite3.Connection, code: str) -> int:
        return conn.execute("SELECT COALESCE(MAX(seq), 0) FROM room_events WHERE code = ?", (code,)).fetchone()[0]

    @staticmethod
    def _insert_event(conn: sqlite3.Connection, code: str, seq: int, event: RoomEventInput, now: float) -> None:
        conn.execute(
            """
            INSERT INTO room_events (code, seq, decision_key, kind, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (code, seq, event.decision_key, event.kind, _encode_json(event.payload), now),
        )

    def commit_frame(
        self,
        code: str,
        revision: Revision,
        *,
        views: Mapping[str, Mapping[str, Any]],
        events: list[RoomEventInput] | None = None,
        state: str | None = None,
        meta: Mapping[str, Any] | None = None,
        match: Mapping[str, Any] | None = None,
        header: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
        tokens: Mapping[str, str] | None = None,
        receipt: tuple[str, dict | None] | None = None,
        touch: bool = False,
        wake_at: float | None = None,
        boards: tuple[str, ...] = (),
    ) -> int:
        """Compare and swap one transition, independent of how many replay records it appends."""
        if state is not None and state not in ROOM_STATES:
            raise ValueError(f"Unsupported room state {state!r}.")
        now = float(self.clock())
        event_list = list(events or ())
        with self.db.write_transaction() as conn:
            row = self._check(conn, code, revision)
            if receipt is not None and self.commands.result_in(conn, receipt[0]) is not None:
                raise DuplicateDecisionError(f"Room {code!r} already committed command {receipt[0]!r}.")
            old = _row_to_room(row)
            if metadata is not None:
                header = {**old.header, **metadata}
            previous = {r["seat"]: json.loads(r["view_json"]) for r in conn.execute(
                "SELECT seat, view_json FROM room_views WHERE code = ?", (code,),
            )}
            seq = revision.seq + 1
            if event_list:
                cursor = self._cursor(conn, code)
                for event in event_list:
                    cursor += 1
                    try:
                        self._insert_event(conn, code, cursor, event, now)
                    except sqlite3.IntegrityError as error:
                        raise DuplicateDecisionError(
                            f"Room {code!r} already committed decision_key {event.decision_key!r}."
                        ) from error
            if tokens is not None:
                old_tokens = {str(k): str(v) for k, v in json.loads(row["tokens_json"]).items()}
                new_tokens = {str(k): str(v) for k, v in tokens.items()}
                if new_tokens != old_tokens:
                    existing_clients = {
                        str(r["seat"]): str(r["client"])
                        for r in conn.execute(
                            "SELECT seat, client FROM room_clients WHERE code = ?",
                            (code,),
                        ).fetchall()
                    }
                    # Hello and a replacement join race in the same SQLite writer queue.
                    for token in old_tokens.keys() - new_tokens.keys():
                        if old_tokens[token] in existing_clients:
                            raise PlayerError("seat_taken", "That invited seat has already been claimed.")
                    remapped_clients: dict[str, str] = {}
                    for token, new_seat in new_tokens.items():
                        old_seat = old_tokens.get(token)
                        if old_seat is not None and old_seat in existing_clients:
                            remapped_clients[new_seat] = existing_clients[old_seat]
                    conn.execute("DELETE FROM room_clients WHERE code = ?", (code,))
                    for seat, client_label in remapped_clients.items():
                        conn.execute(
                            "INSERT INTO room_clients (code, seat, client) VALUES (?, ?, ?)",
                            (code, seat, client_label),
                        )
                active_seats = {str(seat) for seat in tokens.values()}
                if active_seats:
                    placeholders = ",".join("?" for _ in active_seats)
                    conn.execute(
                        f"DELETE FROM room_views WHERE code = ? AND seat NOT IN ({placeholders})",
                        (code, *sorted(active_seats)),
                    )
                else:
                    conn.execute("DELETE FROM room_views WHERE code = ?", (code,))
            for seat, view in views.items():
                conn.execute(
                    """
                    INSERT INTO room_views (code, seat, seq, view_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (code, seat) DO UPDATE SET
                        seq = excluded.seq,
                        view_json = excluded.view_json,
                        updated_at = excluded.updated_at
                    """,
                    (code, str(seat), seq, _encode_json(dict(view)), now),
                )
            cursor = conn.execute(
                """
                UPDATE rooms
                SET state = ?,
                    meta_json = ?,
                    match_json = ?,
                    header_json = ?,
                    tokens_json = ?,
                    last_seq = ?,
                    updated_at = ?,
                    idle_at = ?
                WHERE code = ? AND game = ?
                """,
                (
                    row["state"] if state is None else state,
                    row["meta_json"] if meta is None else _encode_json(dict(meta)),
                    row["match_json"] if match is None else _encode_json(dict(match)),
                    row["header_json"] if header is None else _encode_json(dict(header)),
                    row["tokens_json"] if tokens is None else _encode_json(dict(tokens)),
                    seq,
                    now,
                    now if touch else float(row["idle_at"]),
                    code,
                    self.game,
                ),
            )
            if cursor.rowcount != 1:
                raise RoomChanged(code)
            if receipt is not None:
                id, answer = receipt
                self.commands.finish_in(conn, id, dict(ok = True, seq = seq) if answer is None else answer)
            current = _row_to_room(conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone())
            self._project(conn, current, previous, views, old)
            if wake_at is not None and current.state == "active":
                self._wake_in(conn, code, current.created_at, wake_at, board = "")
            outstanding = {row[0] for row in conn.execute(
                "SELECT board FROM room_clocks WHERE code = ? AND board != ''", (code,),
            )}
            for board in outstanding.difference(boards):
                conn.execute("DELETE FROM room_clocks WHERE code = ? AND board = ?", (code, board))
            for board in boards:
                if board not in outstanding:
                    self._wake_in(conn, code, current.created_at, now, board = board)
            return seq

    def update_header(self, code: str, updates: Mapping[str, Any]) -> RoomRow | None:
        """Atomically merge non-gameplay metadata fields into ``header_json`` (e.g. ``review_id``)."""
        now = float(self.clock())
        with self.db.write_transaction() as conn:
            row = conn.execute(
                "SELECT * FROM rooms WHERE code = ? AND game = ?",
                (code, self.game),
            ).fetchone()
            if row is None:
                return None
            header = json.loads(row["header_json"])
            header.update(updates)
            conn.execute(
                "UPDATE rooms SET header_json = ?, updated_at = ? WHERE code = ? AND game = ?",
                (_encode_json(header), now, code, self.game),
            )
            updated = conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
            assert updated is not None
            return _row_to_room(updated)

    def expired_codes(self, *, idle_ttl_seconds: float) -> list[str]:
        cutoff = float(self.clock()) - float(idle_ttl_seconds)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT code FROM rooms WHERE game = ? AND idle_at <= ? ORDER BY idle_at, code",
                (self.game, cutoff),
            ).fetchall()
            return [str(row["code"]) for row in rows]

    def begin_eviction(self, room: RoomRow, *, idle_before: float | None) -> bool:
        """Close the observed frame only. An outstanding player command pins an idle room."""
        with self.db.write_transaction() as conn:
            if idle_before is not None:
                submitted = conn.execute("""SELECT i.submission FROM room_inputs i
                    JOIN room_bindings USING(code, submission) WHERE i.code = ?""", (room.code,))
                if any(self.commands.result_in(conn, row[0]) is None for row in submitted):
                    return False
            return conn.execute(
                """UPDATE rooms SET state = CASE WHEN state = 'over' THEN 'over' ELSE 'closed' END
                   WHERE game = ? AND code = ? AND created_at = ? AND state = ? AND last_seq = ?
                     AND (? IS NULL OR idle_at <= ?)""",
                (self.game, room.code, room.created_at, room.state, room.last_seq, idle_before, idle_before),
            ).rowcount == 1

    def delete_in(self, conn: sqlite3.Connection, room: RoomRow) -> bool:
        return conn.execute(
            "DELETE FROM rooms WHERE code = ? AND game = ? AND created_at = ? AND last_seq = ?",
            (room.code, self.game, room.created_at, room.last_seq),
        ).rowcount == 1

    def delete(self, room: RoomRow) -> bool:
        with self.db.write_transaction() as conn:
            return self.delete_in(conn, room)
