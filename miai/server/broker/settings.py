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
"""Read named settings and check how pools consume their queues."""

from __future__ import annotations

from dataclasses import MISSING, fields
import re
from typing import TypeVar

NAME = re.compile(r"[a-z][a-z0-9._-]*")
T = TypeVar("T")


def arguments(cls: type, value: object) -> dict:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise ValueError(f"{cls.__name__} must be a table with string keys.")
    declared = {field.name: field for field in fields(cls)}
    unknown = value.keys() - declared.keys()
    missing = {name for name, field in declared.items() if field.default is MISSING and field.default_factory is MISSING} - value.keys()
    if unknown or missing:
        raise ValueError(f"{cls.__name__}: unknown keys {sorted(unknown)}, missing keys {sorted(missing)}.")
    return value


def named(cls: type[T], values: object) -> dict[str, T]:
    if type(values) is not dict or any(type(name) is not str or NAME.fullmatch(name) is None for name in values):
        raise ValueError("Broker configuration names contain only lowercase letters, digits, dots, underscores and hyphens.")
    return {name: cls(**arguments(cls, value)) for name, value in values.items()}


def check_queue_list(queues: list[str]) -> None:
    if type(queues) is not list or not queues or any(type(queue) is not str for queue in queues):
        raise ValueError("A pool consumes a nonempty list of queue names.")


def check_pool_consumption(queues: list[str], *, prefetch: int, slots: int, shared_slots: bool) -> None:
    if type(shared_slots) is not bool:
        raise ValueError("shared_slots must be a boolean.")
    if prefetch < slots:
        raise ValueError("Prefetch must cover the consumer's compute slots.")
    if len(set(queues)) != len(queues):
        raise ValueError("A pool consumes a queue once.")


def check_queue_owners(queues: dict, pools: dict) -> None:
    consumed = [queue for pool in pools.values() for queue in pool.queues]
    if sorted(consumed) != sorted(queues):
        raise ValueError("Every declared queue belongs to exactly one pool.")
