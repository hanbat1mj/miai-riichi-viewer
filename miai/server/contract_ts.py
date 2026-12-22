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
"""TypeScript for the pages, emitted from a derived contract (``miai.server.contract``).

Covers exactly the JSON Schema pydantic and FastAPI emit for our declarations: objects with required and optional
keys, ``additionalProperties`` (closed, open, or a map whose keys ``propertyNames`` may name), arrays, tuples
(``prefixItems``), ``const`` and ``enum``, ``anyOf``/``oneOf`` (discriminated or not: TypeScript narrows on the
literal fields), ``$ref`` and nullable types. Any other keyword is refused rather than emitted loosely, so a
declaration this emitter cannot express fails the contract test instead of reaching a page as ``unknown``.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping

# Keywords that constrain values without changing their TypeScript type.
_CONSTRAINTS = frozenset({
    "default", "format", "pattern", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
    "minLength", "maxLength", "minItems", "maxItems", "discriminator",
})
_PRIMITIVES = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}
_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_REF = re.compile(r"#/components/schemas/(.+)")


def type_name(schema_name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_$]", "_", schema_name)
    if not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"The schema name {schema_name!r} makes no TypeScript name.")
    return name


def _key(name: str) -> str:
    return name if _IDENTIFIER.fullmatch(name) else json.dumps(name)


def _literal(value: Any) -> str:
    if value is None or isinstance(value, (bool, int, float, str)):
        return json.dumps(value, ensure_ascii = False)
    raise ValueError(f"No TypeScript literal for {value!r}.")


def _union(members: list[str]) -> str:
    unique = list(dict.fromkeys(members))
    return unique[0] if len(unique) == 1 else " | ".join(unique)


def _grouped(text: str) -> str:
    """A type as an array's element, where a union needs parentheses."""
    return f"({text})" if " | " in text else text


def ts_type(schema: Mapping[str, Any]) -> str:
    unknown = set(schema) - _CONSTRAINTS - {
        "$ref", "const", "enum", "anyOf", "oneOf", "type", "properties", "required", "additionalProperties",
        "propertyNames", "items", "prefixItems",
    }
    if unknown:
        raise ValueError(f"The schema keywords {sorted(unknown)} have no TypeScript form here: {dict(schema)!r}.")
    if "$ref" in schema:
        found = _REF.fullmatch(schema["$ref"])
        if found is None:
            raise ValueError(f"A reference outside the contract's schemas: {schema['$ref']!r}.")
        return type_name(found.group(1))
    if "const" in schema:
        return _literal(schema["const"])
    if "enum" in schema:
        return _union([_literal(value) for value in schema["enum"]])
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return _union([ts_type(member) for member in schema[key]])
    kind = schema.get("type")
    if kind is None:
        # Pydantic's schema for a value it does not constrain (``Any``, or a type variable left open).
        return "unknown"
    if kind in _PRIMITIVES:
        return _PRIMITIVES[kind]
    if kind == "array":
        if "prefixItems" in schema:
            if schema.get("minItems") != len(schema["prefixItems"]) or schema.get("maxItems") != len(schema["prefixItems"]):
                raise ValueError(f"A tuple of open length has no TypeScript form here: {dict(schema)!r}.")
            return "[" + ", ".join(ts_type(item) for item in schema["prefixItems"]) + "]"
        return f"{_grouped(ts_type(schema['items']))}[]"
    if kind == "object":
        return _object(schema)
    raise ValueError(f"The schema type {kind!r} has no TypeScript form here.")


def _members(schema: Mapping[str, Any]) -> list[str]:
    """``key: Type`` for each named key of an object, ``key?: Type`` for one it may leave out."""
    if schema.get("additionalProperties") not in (None, False):
        raise ValueError(f"An object with both named and open keys has no TypeScript form here: {dict(schema)!r}.")
    required = set(schema.get("required", ()))
    return [f"{_key(name)}{'' if name in required else '?'}: {ts_type(value)}" for name, value in schema["properties"].items()]


def _object(schema: Mapping[str, Any]) -> str:
    extra = schema.get("additionalProperties")
    if "properties" in schema:
        members = _members(schema)
        return "{ " + "; ".join(members) + " }" if members else "Record<string, never>"
    if extra is None or extra is True:
        return "Record<string, unknown>"
    if extra is False:
        return "Record<string, never>"
    value = ts_type(extra)
    if "propertyNames" in schema:
        return f"Partial<Record<{ts_type(schema['propertyNames'])}, {value}>>"
    return f"Record<string, {value}>"


def _declaration(name: str, schema: Mapping[str, Any]) -> str:
    if schema.get("type") == "object" and "properties" in schema:
        ts_type(schema)  # refuses a keyword it cannot express
        return f"export interface {name} {{\n" + "".join(f"  {member};\n" for member in _members(schema)) + "}"
    return f"export type {name} = {ts_type(schema)};"


def _constant(name: str, value: Any) -> str:
    return f"export const {name.upper()} = {json.dumps(value, ensure_ascii = False)} as const;"


def _operation_parts(operation: Mapping[str, Any]) -> dict[str, str]:
    parameters = operation.get("parameters", [])
    unknown = {parameter["in"] for parameter in parameters} - {"path", "query", "header"}
    if unknown:
        raise ValueError(f"Page routes take no {sorted(unknown)} parameters here.")

    def fields(place: str) -> str:
        found = [parameter for parameter in parameters if parameter["in"] == place]
        if not found:
            return "never"
        return "{ " + "; ".join(
            f"{_key(parameter['name'])}{'' if parameter['required'] else '?'}: {ts_type(parameter['schema'])}"
            for parameter in found
        ) + " }"

    body = "never"
    if "requestBody" in operation:
        body = ts_type(operation["requestBody"]["content"]["application/json"]["schema"])
    answer = operation["responses"]["200"]["content"]["application/json"]["schema"]
    parts = dict(params = fields("path"), query = fields("query"), body = body, response = ts_type(answer))
    if any(parameter["in"] == "header" for parameter in parameters):
        parts["headers"] = fields("header")
    if "202" in operation["responses"]:
        parts["accepted"] = ts_type(operation["responses"]["202"]["content"]["application/json"]["schema"])
    return parts


def _paths(paths: Mapping[str, Any]) -> str:
    entries = []
    for path, item in sorted(paths.items()):
        for method, operation in sorted(item.items()):
            parts = _operation_parts(operation)
            fields = "\n".join(f"    {key}: {value};" for key, value in parts.items())
            entries.append(f"  {json.dumps(f'{method.upper()} {path}')}: {{\n{fields}\n  }};")
    return "export interface Paths {\n" + "\n".join(entries) + "\n}"


def render(
    *,
    source: str,
    schemas: Mapping[str, Any],
    roots: Mapping[str, Any],
    paths: Mapping[str, Any] | None,
    constants: Mapping[str, Any],
) -> str:
    """One generated module: every named type, the named roots, the page routes (when given) and the constants."""
    names = [type_name(name) for name in schemas]
    if len(set(names)) != len(names):
        raise ValueError("Two schema names make the same TypeScript name.")
    blocks = [f"// Generated from {source} by miai/server/contract_ts.py; do not edit by hand.", ""]
    blocks += [_constant(name, value) for name, value in sorted(constants.items())]
    blocks.append("")
    for name, schema in sorted(schemas.items()):
        blocks += [_declaration(type_name(name), schema), ""]
    for name, schema in sorted(roots.items()):
        if schema.get("$ref") != f"#/components/schemas/{name}":
            blocks += [f"export type {name} = {ts_type(schema)};", ""]
    if paths is not None:
        blocks += [_paths(paths), ""]
    return "\n".join(blocks)


def field_constraints(schemas: Mapping[str, Any]) -> dict[str, Any]:
    """Expose the actual property bounds to controls and link readers."""
    keys = _CONSTRAINTS - {"default", "discriminator"}
    result = {}
    for name, schema in sorted(schemas.items()):
        fields = {}
        for field, definition in sorted(schema.get("properties", {}).items()):
            bounds = {k: definition[k] for k in sorted(keys.intersection(definition))}
            if bounds:
                fields[field] = bounds
        if fields:
            result[name] = fields
    return result


def render_game(contract: Mapping[str, Any]) -> str:
    """``miai/<game>/frontend/src/generated/contract.ts``."""
    return render(
        source = f"miai/{contract['game']}/contract.json",
        schemas = contract["schemas"],
        roots = contract["socket"],
        paths = contract["paths"],
        constants = dict(player_error_codes = contract["error_codes"],
                         field_constraints = field_constraints(contract["schemas"]), **contract["constants"]),
    )


def render_shared(shared: Mapping[str, Any]) -> str:
    """``miai/ui/src/generated/sharedContract.ts``: what @miai/ui reads of every game's contract."""
    return render(
        source = "miai/server/wire.py",
        schemas = shared["schemas"],
        roots = shared["roots"],
        paths = None,
        constants = shared["constants"],
    )


__all__ = ["render", "render_game", "render_shared", "ts_type", "type_name"]
