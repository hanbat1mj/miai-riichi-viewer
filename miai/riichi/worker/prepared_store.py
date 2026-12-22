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
"""Atomic, verified portable review frames; inputs have a model-free reader."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from zipfile import BadZipFile

import numpy as np
from pydantic import Field

from riichi_runtime.game.prepared_review import SCHEMA, PreparedReview

from miai.server.file_io import file_lock as lock_descriptor, publish, sync_directory
from miai.riichi.review_store import REVIEW_ID, ReviewStore
from miai.riichi.artifact_contract import FRAME_CONTRACT, ArtifactIdentity
from miai.server.broker.jobs import JobTable
from miai.server.broker.schemas import Body
from miai.riichi.messages import FramesReference


class FramesHeader(Body):
    contract_sha256: str = Field(pattern = '^[0-9a-f]{64}$')
    schema_id: str = Field(alias = 'schema', min_length = 1)
    pin: str = Field(pattern = '^[0-9a-f]{40}$')
    version: str
    job: str = Field(pattern = '^[0-9a-f]{20}$')
    shapes: dict[str, list[int]]
    sha256: str = Field(pattern = '^[0-9a-f]{64}$')


class InvalidFrames(ValueError):
    """An explicit re-Prepare is required before any forward."""


class FramesIdentityMismatch(ValueError):
    """Verified output from another producer, not a failed job attempt."""

    def __init__(self, actual: ArtifactIdentity, expected: ArtifactIdentity) -> None:
        super().__init__('Verified frames belong to another producer identity.')
        self.actual, self.expected = actual, expected


def read_container(path: Path) -> tuple[FramesHeader, bytes]:
    with np.load(path, allow_pickle = False) as outer:
        if set(outer.files) != {'header', 'payload'}:
            raise ValueError('Invalid frame container.')
        header, payload = outer['header'], outer['payload']
        if any(array.dtype != np.uint8 or array.ndim != 1 for array in (header, payload)):
            raise ValueError('Invalid frame container.')
        return FramesHeader.model_validate_json(header.tobytes()), payload.tobytes()


class PreparedStore:
    def __init__(self, archive: ReviewStore, jobs: JobTable, *, identities: dict[int, ArtifactIdentity]) -> None:
        if SCHEMA != FRAME_CONTRACT['metadata']:
            raise ValueError('The pinned engine and declared prepared metadata disagree.')
        self.archive, self.jobs, self.identities = archive, jobs, identities
        self.digest, = {identity.digest for identity in identities.values()}
        self.frames = archive.directory / 'frames'
        self.frames.mkdir(exist_ok = True)

    def path(self, id: str) -> Path:
        if REVIEW_ID.fullmatch(id) is None:
            raise ValueError('A preparation artifact requires a server content id.')
        return self.frames / f'{id}.{self.digest}.npz'

    def encoded(self, id: str, prepared: PreparedReview) -> tuple[bytes, FramesReference]:
        identity = self.identities[prepared.players]
        if prepared.encoding != identity.encoding:
            raise ValueError('Prepared encoding differs from the store descriptor.')
        arrays = prepared.arrays()
        payload = io.BytesIO()
        np.savez(payload, **arrays)
        data = payload.getvalue()
        header = FramesHeader(contract_sha256 = identity.digest, schema = identity.format, pin = identity.pin, version = identity.encoding, job = id,
            shapes = {name: list(array.shape) for name, array in arrays.items()}, sha256 = hashlib.sha256(data).hexdigest())
        output = io.BytesIO()
        np.savez(output, header = np.frombuffer(header.model_dump_json(by_alias = True).encode(), dtype = np.uint8),
                 payload = np.frombuffer(data, dtype = np.uint8))
        return output.getvalue(), FramesReference(contract_sha256 = header.contract_sha256, id = id, sha256 = header.sha256, bytes = len(data))

    def revision(self, id: str) -> tuple | None:
        try:
            stat = self.path(id).stat()
        except FileNotFoundError:
            return None
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def write(self, id: str, prepared: PreparedReview) -> FramesReference | None:
        """Stage bytes off-lock, then install one verified output for a live job."""
        data, reference = self.encoded(id, prepared)
        # A successor may sweep while the old producer is still staging its payload.
        # Register a live writer under the archive lock, then release it for all data I/O.
        with self.archive.locked():
            stream = tempfile.NamedTemporaryFile(dir = self.frames, suffix = '.partial', delete = False)
            lock_descriptor(stream.fileno())
        with stream:
            partial = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                while True:
                    revision = self.revision(id)
                    try:
                        existing_reference, existing = self.read(id, seat = prepared.seat, bot = prepared.bot)
                    except (InvalidFrames, FramesIdentityMismatch):
                        existing_reference = None
                    with self.archive.locked():
                        row = self.jobs.get(id)
                        if row is None or row['state'] != 'queued':
                            return None
                        if revision != self.revision(id):
                            # Another writer installed or retired the candidate;
                            # inspect its immutable output outside the flock.
                            continue
                        if existing_reference is not None:
                            return existing_reference
                        stream.close()
                        publish(partial, self.path(id))
                    return reference
            finally:
                stream.close()
                partial.unlink(missing_ok = True)

    def read(self, id: str, *, seat: int, bot: str) -> tuple[FramesReference, PreparedReview]:
        """Open, verify and decode one immutable container without the archive lock."""
        try:
            header, payload = read_container(self.path(id))
            if header.job != id or header.sha256 != hashlib.sha256(payload).hexdigest():
                raise ValueError('Frame header does not match this preparation contract.')
            reference = FramesReference(contract_sha256 = header.contract_sha256, id = id, sha256 = header.sha256, bytes = len(payload))
            with np.load(io.BytesIO(payload), allow_pickle = False) as stored:
                arrays = {name: stored[name] for name in stored.files}
            if header.shapes != {name: list(array.shape) for name, array in arrays.items()}:
                raise ValueError('Frame shapes differ from their header.')
            metadata = json.loads(arrays['metadata'].tobytes())
            if metadata['seat'] != seat or metadata['bot'] != bot:
                raise ValueError('Prepared seat or bot differs from the job.')
            # Foreign frames return to Prepare without asking the current decoder to read them.
            expected = self.identities[metadata['players']]
            actual = ArtifactIdentity(header.pin, header.schema_id, header.version, header.contract_sha256)
            if actual.format == expected.format and metadata['encoding'] != actual.encoding:
                raise ValueError('Prepared payload and header encodings disagree.')
            if actual != expected:
                raise FramesIdentityMismatch(actual, expected)
            prepared = PreparedReview.from_arrays(arrays)
            if prepared.encoding != expected.encoding:
                raise ValueError('Prepared payload and header encodings disagree.')
            return reference, prepared
        except FramesIdentityMismatch:
            raise
        except (FileNotFoundError, ValueError, KeyError, TypeError, EOFError, UnicodeError, BadZipFile) as error:
            raise InvalidFrames(str(error)) from error

    def discard(self, id: str) -> None:
        """Remove unusable output while holding the archive lock."""
        self.path(id).unlink(missing_ok = True)
        sync_directory(self.frames)

    def remove(self, id: str) -> None:
        """Release a terminal job's frames while holding the archive lock."""
        row = self.jobs.get(id)
        if row is None or row['state'] not in ('done', 'failed'):
            raise ValueError('Only a terminal job can release its frames.')
        self.discard(id)

    def remove_retired_frames(self) -> int:
        """The caller holds the archive lock during startup cleanup."""

        gone = 0
        for path in self.frames.glob('*.npz'):
            row = self.jobs.get(path.stem.split('.')[0])
            if row is None or row['state'] in ('done', 'failed'):
                path.unlink()
                gone += 1
        if gone:
            sync_directory(self.frames)
        return gone

    def sweep(self) -> int:
        """Drop crashed producers' partials without racing an overlapping generation."""

        with self.archive.locked():
            gone = self.remove_retired_frames()
            for path in self.frames.glob('*.partial'):
                try:
                    with path.open("rb") as candidate:
                        lock_descriptor(candidate.fileno(), wait = False)
                    path.unlink()
                    gone += 1
                except (FileNotFoundError, BlockingIOError):
                    continue
            if gone:
                sync_directory(self.frames)
            return gone
