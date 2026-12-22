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
"""Read the local Action API history, including archived days."""

from __future__ import annotations

import datetime as dt
import gzip
import json
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator

UTC = dt.timezone.utc


def day_of(t: float) -> str:
    return dt.datetime.fromtimestamp(t, UTC).date().isoformat()


class RequestStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def paths(self, since: float, until: float) -> Iterator[Path]:
        first, last = day_of(since), day_of(until)
        for folder in sorted(path for path in self.root.iterdir() if path.is_dir()):
            try:
                dt.date.fromisoformat(folder.name)
            except ValueError:
                continue
            if not first <= folder.name <= last:
                continue
            # Enumerating trusted entries, never turning a caller's id/route/address into a pathname.
            streams = {}
            for path in sorted(folder.glob('*.jsonl*')):
                if path.name.endswith(('.jsonl', '.jsonl.gz')):
                    # Archive publication precedes removal of the plain file.
                    streams[path.name.removesuffix('.gz')] = path
            yield from streams.values()

    @staticmethod
    @contextmanager
    def open_stream(path: Path) -> Iterator[BinaryIO]:
        if path.suffix == '.gz':
            with gzip.open(path, 'rb') as source:
                yield source
            return
        try:
            source = path.open('rb')
        except FileNotFoundError:
            # The writer published this same stream's archive after enumeration.
            source = gzip.open(path.with_name(path.name + '.gz'), 'rb')
        with source:
            yield source

    def records(self, since: float, until: float, *, stream: str | None = None) -> Iterator[dict]:
        for path in self.paths(since, until):
            name = path.name.removesuffix(".gz").removesuffix(".jsonl")
            if stream is not None and name != stream:
                continue
            for record in self.read_file(path):
                if since <= record["t"] <= until:
                    yield record

    @staticmethod
    def read_file(path: Path) -> Iterator[dict]:
        with RequestStore.open_stream(path) as lines:
            for line in lines:
                if not line.endswith(b'\n'):
                    break
                yield json.loads(line)

    def tails(self, since: float, until: float, offsets: dict[str, int], *, stream: str | None = None) -> Iterator[tuple[dict, str, int]]:
        """Read only records after each checkpoint's uncompressed byte offset."""

        for path in self.paths(since, until):
            name = path.name.removesuffix(".gz").removesuffix(".jsonl")
            if stream is not None and name != stream:
                continue
            key = f"{path.parent.name}/{name}"
            with self.open_stream(path) as source:
                source.seek(offsets.get(key, 0))
                for line in iter(source.readline, b""):
                    if not line.endswith(b"\n"):
                        break
                    yield json.loads(line), key, source.tell()
