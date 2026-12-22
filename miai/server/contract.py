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
"""A game's page contract, derived from the server that keeps it.

The contract is what the server's own declarations say crosses the page boundary: the OpenAPI of the routes its pages
call (``PageRoute``), the JSON schemas of the socket messages its adapter declares, the error codes and the constants
the server itself uses. Nothing in it is written by hand. Each game's server suite derives it from the real app and
checks it against the committed ``miai/<game>/contract.json``, whose SHA-256 is the game's protocol identity
(``miai.server.protocol``); the pages' TypeScript is emitted from the same derivation (``miai.server.contract_ts``).

Which of the game's services serves each page route is derived beside it, into ``miai/<game>/servers.json``, and is
not part of the contract: a route moved to another service changes what a site routes, not what a page reads.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import RouteContext, iter_route_contexts
from pydantic import TypeAdapter

from miai.server.protocol import PageRoute
from miai.server.wire import SHARED_CONSTANTS, SHARED_TYPES

REF_TEMPLATE = "#/components/schemas/{model}"
# Words for people reading a schema, not part of what crosses the boundary: a renamed handler or a docstring never
# changes a contract. ``operationId`` is FastAPI's name for the handler function.
DESCRIPTIVE = frozenset({"title", "description", "summary", "examples", "operationId"})
# Keys whose values are maps of names (a property, a type, a path or a status), whose own keys are never descriptive.
NAMED_MAPS = frozenset({"properties", "schemas", "paths", "responses", "content", "mapping", "$defs"})


def without_descriptions(node: Any) -> Any:
    if isinstance(node, list):
        return [without_descriptions(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {
        key: ({name: without_descriptions(item) for name, item in value.items()} if key in NAMED_MAPS
              else without_descriptions(value))
        for key, value in node.items() if key not in DESCRIPTIVE
    }


def page_routes(apps: Iterable[FastAPI]) -> list[RouteContext]:
    """Every route a page calls, in its app, wherever its router was included."""
    return [context for app in apps for context in iter_route_contexts(app.routes)
            if isinstance(context.original_route, PageRoute)]


def route_servers(apps: Mapping[str, FastAPI]) -> dict[str, str]:
    """The service that serves each page route's path. A path two services serve is an error: a site routes by path."""

    servers: dict[str, str] = {}
    for service, app in apps.items():
        for context in page_routes([app]):
            path = context.original_route.path
            if path in servers and servers[path] != service:
                raise ValueError(f"The page route {path} is served by both {servers[path]} and {service}.")
            servers[path] = service
    return dict(sorted(servers.items()))


def named_schemas(roots: Mapping[str, tuple[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The JSON schema of each named root type (``name: (mode, type)``) and every type they name, in one namespace."""
    answers, defs = TypeAdapter.json_schemas(
        [(name, mode, TypeAdapter(declared)) for name, (mode, declared) in roots.items()],
        ref_template = REF_TEMPLATE,
    )
    return {name: answers[(name, mode)] for name, (mode, _) in roots.items()}, defs.get("$defs", {})


def merged(*namespaces: Mapping[str, Any]) -> dict[str, Any]:
    """One namespace of named types; a name two different declarations share is an error."""
    schemas: dict[str, Any] = {}
    for namespace in namespaces:
        for name, schema in namespace.items():
            if name in schemas and schemas[name] != schema:
                raise ValueError(f"Two different declarations are both named {name!r}.")
            schemas[name] = schema
    return schemas


def derive_contract(*, game: str, error_codes: tuple[str, ...], apps: Iterable[FastAPI], adapter: Any, constants: Mapping[str, Any]) -> dict[str, Any]:
    """``apps`` are the game's real page servers and ``adapter`` the one its room server runs with; ``constants`` are
    the values the page shares with the server, imported from where the server uses them."""
    openapi = get_openapi(title = game, version = "", routes = page_routes(apps))
    socket, socket_types = named_schemas(dict(
        PageMessage = ("validation", adapter.inbound),
        ServerMessage = ("serialization", adapter.outbound),
    ))
    contract = dict(
        game = game,
        error_codes = list(error_codes),
        constants = dict(constants),
        **without_descriptions(dict(
            paths = openapi["paths"],
            schemas = merged(openapi["components"]["schemas"], socket_types),
            socket = socket,
        )),
    )
    # HTTP and socket error envelopes are shared. Limit both unions to this app's vocabulary
    # so a new analysis refusal cannot invalidate every card table.
    for name in ("ErrorDetail", "Refusal"):
        if name in contract["schemas"]:
            field = contract["schemas"][name]["properties"]["code"]
            field["enum"] = [code for code in field["enum"] if code in error_codes]
    # Tuples and the like become what the committed file holds.
    return json.loads(json.dumps(contract))


def shared_contract() -> dict[str, Any]:
    """What @miai/ui reads of every game's contract (``miai.server.wire.SHARED_TYPES``)."""
    roots, types = named_schemas({name: ("serialization", declared) for name, declared in SHARED_TYPES.items()})
    return json.loads(json.dumps(dict(
        constants = dict(SHARED_CONSTANTS),
        **without_descriptions(dict(schemas = types, roots = roots)),
    )))


def contract_text(contract: Mapping[str, Any]) -> str:
    """The committed bytes of a contract (or of a game's servers); a contract's SHA-256 is its game's identity."""
    return json.dumps(contract, ensure_ascii = False, sort_keys = True, indent = 2) + "\n"


__all__ = [
    "contract_text",
    "derive_contract",
    "merged",
    "named_schemas",
    "page_routes",
    "route_servers",
    "shared_contract",
    "without_descriptions",
]
