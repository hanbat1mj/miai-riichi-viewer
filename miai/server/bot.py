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
"""Explicit identity contract for the bot served by a Miai process."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_BACKEND_PATTERN = re.compile(r"^[a-z][a-z0-9-]*$")
# "legacy" marks a match record whose served model was never recorded.
_VERSION_PATTERN = re.compile(r"^(?:[0-9]{4}(?:[0-9]{2}|[b-z])?|v[1-9][0-9]*(?:-preview)?|legacy)$")
_STATE_KEYS = frozenset({"backend", "version", "checkpoint"})


def _validated_text(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Bot {field_name} must be a string, got {type(value).__name__}.")
    if not value or value != value.strip():
        raise ValueError(f"Bot {field_name} must be non-empty with no surrounding whitespace.")
    if any(ord(character) < 32 for character in value):
        raise ValueError(f"Bot {field_name} must not contain control characters.")
    return value


@dataclass(frozen = True)
class BotIdentity:
    """The exact model/runtime identity fixed for one server process and room."""

    backend: str
    version: str
    checkpoint: str

    def __post_init__(self) -> None:
        backend = _validated_text(self.backend, field_name = "backend")
        version = _validated_text(self.version, field_name = "version")
        checkpoint = _validated_text(self.checkpoint, field_name = "checkpoint")
        if _BACKEND_PATTERN.fullmatch(backend) is None:
            raise ValueError(
                "Bot backend must use lower-case machine notation "
                f"([a-z][a-z0-9-]*), got {backend!r}."
            )
        if _VERSION_PATTERN.fullmatch(version) is None:
            raise ValueError(
                "Bot version must use a four-digit release number, YYMMDD, a letter-suffixed release, vN, vN-preview or legacy, "
                f"got {version!r}."
            )
        object.__setattr__(self, "backend", backend)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "checkpoint", checkpoint)

    def to_public_payload(self) -> dict[str, str]:
        """Identity safe to expose in room metadata and the public API."""
        return {
            "backend": self.backend,
            "version": self.version,
        }

    def to_state(self) -> dict[str, str]:
        """Full provenance for persistence and append-only match logs."""
        return {
            **self.to_public_payload(),
            "checkpoint": self.checkpoint,
        }

    @classmethod
    def from_state(cls, state: Any) -> "BotIdentity":
        if not isinstance(state, dict):
            raise ValueError(f"Bot identity state must be an object, got {type(state).__name__}.")
        keys = frozenset(state)
        if keys != _STATE_KEYS:
            missing = sorted(_STATE_KEYS - keys)
            extra = sorted(keys - _STATE_KEYS)
            raise ValueError(
                f"Bot identity state has missing keys {missing} and extra keys {extra}."
            )
        return cls(
            backend = state["backend"],
            version = state["version"],
            checkpoint = state["checkpoint"],
        )


def public_bot_identity_from_record(record: dict) -> dict[str, str]:
    """Read the public provenance of a match record."""
    return BotIdentity.from_state(record.get("bot")).to_public_payload()


__all__ = ["BotIdentity", "public_bot_identity_from_record"]
