#
# Copyright (c) 2026 IndustryFusion Foundation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
"""Answers of a context broker and PostgREST, recorded in form from the real services."""

from __future__ import annotations

import json
from urllib.parse import parse_qsl, unquote

import httpx
from fastapi import FastAPI

from app.api import errors, ngsi
from app.ngsi.broker import ContextBroker
from app.ngsi.history import AttributeHistory
from app.ngsi.prefixes import ContextPrefixes
from tests.conftest import make_settings

IRI = "https://industry-fusion.com/types/v0.9/"
MACHINE = "urn:x:cutter:1"
TOKEN = "header.secret-operator-token.signature"


def cutter() -> dict:
    return {
        "id": MACHINE,
        "type": f"{IRI}cutter",
        f"{IRI}temp": {
            "type": "Property",
            "value": 42,
            "unitCode": "CEL",
            f"{IRI}limit": {"type": "Property", "value": 99},
            f"{IRI}low": {"type": "Property", "value": 1},
        },
        f"{IRI}state": {"type": "Property", "value": "ON"},
        f"{IRI}many": [
            {"type": "Property", "value": 1, "datasetId": "urn:d:1"},
            {"type": "Property", "value": 2, "datasetId": "urn:d:2"},
        ],
    }


class Broker:
    """A fake broker that behaves as the real one was measured to, and records requests."""

    def __init__(self) -> None:
        self.entities: dict[str, dict] = {MACHINE: cutter()}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/ngsi-ld/v1")
        params = dict(request.url.params)
        if path == "/types":
            types = sorted({e["type"] for e in self.entities.values()})
            return httpx.Response(200, json={"typeList": types[0] if len(types) == 1 else types})
        if path == "/attributes":
            names = {k for e in self.entities.values() for k in e if k not in ("id", "type")}
            return httpx.Response(200, json={"attributeList": sorted(names)})
        if path == "/entities" and request.method == "GET":
            return self._query(params)
        if path == "/entityOperations/upsert":
            return self._upsert(request)
        if path == "/entityOperations/delete":
            ids = json.loads(request.content)
            for entity_id in ids:
                self.entities.pop(entity_id, None)
            return httpx.Response(204)
        if path.startswith("/entities/"):
            return self._entity(request, path)
        return httpx.Response(404)

    def _query(self, params: dict) -> httpx.Response:
        found = list(self.entities.values())
        if params.get("type") not in (None, "*"):
            found = [e for e in found if e["type"] == params["type"]]
        if "id" in params:
            found = [e for e in found if e["id"] in params["id"].split(",")]
        if "q" in params and "((" in params["q"]:
            return httpx.Response(500, json={"title": "Internal error"})
        if "attrs" in params:  # as the broker: only those attributes, and only entities with one of them
            names = params["attrs"].split(",")
            found = [
                {k: v for k, v in e.items() if k in ("id", "type") or k in names}
                for e in found
                if any(name in e for name in names)
            ]
        total = len(found)
        offset = int(params.get("offset", 0))
        limit = int(params.get("limit", 20))
        reported = 0 if limit == 0 or offset >= total > 0 else total  # as measured: 0 past the end
        return httpx.Response(200, json=found[offset : offset + limit], headers={"NGSILD-Results-Count": str(reported)})

    def _upsert(self, request: httpx.Request) -> httpx.Response:
        created, errors_ = [], []
        success = []
        for entity in json.loads(request.content):
            if "@context" in entity and request.headers["content-type"] != "application/ld+json":
                errors_.append({"entityId": entity["id"], "error": {"detail": "@context entry in body is not allowed"}})
            elif entity["id"].endswith("reject"):
                errors_.append({"entityId": entity["id"], "error": {"detail": "rejected by broker"}})
            else:
                success.append(entity["id"])
                if entity["id"] not in self.entities:
                    created.append(entity["id"])
                    self.entities[entity["id"]] = dict(entity)
                elif request.url.params.get("options") == "update":
                    self.entities[entity["id"]].update(entity)
                else:  # the broker's default: replace
                    self.entities[entity["id"]] = dict(entity)
        if errors_:
            return httpx.Response(207, json={"success": success, "errors": errors_})
        return httpx.Response(201, json=created) if created else httpx.Response(204)

    def _entity(self, request: httpx.Request, path: str) -> httpx.Response:
        raw = request.url.raw_path.decode().split("?")[0].removeprefix("/ngsi-ld/v1/entities/")
        parts = raw.split("/")
        parts[0] = unquote(parts[0])  # as the broker: the ID decoded, after splitting, so an encoded `/` stays in it
        entity = self.entities.get(parts[0])
        if entity is None:
            return httpx.Response(404, json={"title": "Resource not found.", "detail": "Resource not found."})
        if len(parts) == 1:
            if request.method == "GET":
                return httpx.Response(200, json=entity)
            if request.method == "DELETE":
                del self.entities[parts[0]]
                return httpx.Response(204)
            if request.method == "PATCH":
                for name, fragment in json.loads(request.content).items():
                    if "type" not in fragment:
                        return httpx.Response(400, json={"detail": f"The key {name} is an invalid entry."})
                    entity.setdefault(name, {}).update(fragment)
                return httpx.Response(204)
        if parts[1:] == ["attrs"] and request.method == "POST":
            for name, attribute in json.loads(request.content).items():
                if isinstance(entity.get(name), list) and isinstance(attribute, dict):
                    entity[name] = [
                        attribute if i.get("datasetId") == attribute.get("datasetId") else i for i in entity[name]
                    ]
                elif params_no_overwrite(request) and name in entity:
                    continue
                else:
                    entity[name] = attribute
            return httpx.Response(204)
        if len(parts) == 3 and request.method == "PATCH":  # partial attribute update: members given replace
            name = unquote(parts[2])
            fragment = json.loads(request.content)
            existing = entity.get(name)
            instances = existing if isinstance(existing, list) else [existing] if isinstance(existing, dict) else []
            if isinstance(existing, list):
                instances = [i for i in instances if i.get("datasetId") == fragment.get("datasetId")]
            if not instances:
                return httpx.Response(404, json={"detail": "not found"})
            instances[0].update(fragment)
            return httpx.Response(204)
        if len(parts) == 3 and request.method == "DELETE":
            name = unquote(parts[2])
            if isinstance(entity.get(name), list) and "deleteAll" not in request.url.params:
                return httpx.Response(404, json={"detail": "not found"})
            entity.pop(name, None)
            return httpx.Response(204)
        return httpx.Response(405)


def params_no_overwrite(request: httpx.Request) -> bool:
    return request.url.params.get("options") == "noOverwrite"


class Rows:
    """A fake PostgREST over rows, evaluating the filters the backend uses."""

    def __init__(self, tables: dict[str, list[dict]] | None = None, status: int | None = None) -> None:
        self.tables = tables or {"attributes": [], "entities": []}
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status:
            return httpx.Response(self.status, json={"message": "refused"})
        rows = list(self.tables[request.url.path.strip("/")])
        pairs = parse_qsl(request.url.query.decode(), keep_blank_values=True)
        limit, offset, order = 10**9, 0, None
        for key, value in pairs:
            if key == "limit":
                limit = int(value)
            elif key == "offset":
                offset = int(value)
            elif key == "order":
                order = value
            elif key == "or":
                rows = [r for r in rows if _or(r, value)]
            elif key != "select":
                rows = [r for r in rows if _test(r.get(key), value)]
        for part in reversed((order or "").split(",") if order else []):
            column, _, direction = part.partition(".")
            descending = direction.startswith("desc")
            # PostgreSQL puts NULLs last ascending, first descending, unless told otherwise.
            nulls_first = "nullsfirst" in direction or (descending and "nullslast" not in direction)
            present = sorted(
                (r for r in rows if r.get(column) is not None), key=lambda r: r[column], reverse=descending
            )
            missing = [r for r in rows if r.get(column) is None]
            rows = [*missing, *present] if nulls_first else [*present, *missing]
        return httpx.Response(200, json=rows[offset : offset + limit])


def _or(row: dict, value: str) -> bool:
    """`(term,...)`, any of them; a term is `column.op."value"` or `and(term,...)`."""
    assert value.startswith("(") and value.endswith(")")
    terms, _ = _terms(value, 1)
    return any(_term(row, term) for term in terms)


def _terms(text: str, position: int) -> tuple[list, int]:
    """The terms up to the closing parenthesis at their level, and the position after it."""
    terms: list = []
    while text[position] != ")":
        if text.startswith("and(", position):
            inner, position = _terms(text, position + 4)
            terms.append(("and", inner))
        elif text.startswith(("not.is.null", "is.null"), text.index(".", position) + 1):
            end = min(i for i in (text.find(",", position), text.find(")", position)) if i != -1)
            column, _, condition = text[position:end].partition(".")
            terms.append((column, condition, None))
            position = end
        else:
            head_end = text.index('"', position)
            column, op, _ = text[position:head_end].split(".")
            position = head_end + 1
            out = []
            while text[position] != '"':
                if text[position] == "\\":
                    position += 1
                out.append(text[position])
                position += 1
            position += 1
            terms.append((column, op, "".join(out)))
        if text[position] == ",":
            position += 1
    return terms, position + 1


def _term(row: dict, term: tuple) -> bool:
    if term[0] == "and":
        return all(_term(row, inner) for inner in term[1])
    column, op, text = term
    if op in ("is.null", "not.is.null"):
        return (row.get(column) is None) == (op == "is.null")
    actual = row.get(column) or ""
    if op == "eq":
        return actual == text
    if op == "gt":
        return actual > text
    assert op == "like", op
    return actual.endswith(text.removeprefix("*"))


def _test(actual: object, condition: str) -> bool:
    if condition == "not.is.true":
        return actual is not True
    if condition == "is.null":
        return actual is None
    op, _, operand = condition.partition(".")
    if op == "in":
        return actual in _quoted_list(operand)
    if op == "eq":
        return actual == operand
    text = str(actual or "")
    return {"lte": text <= operand, "gte": text >= operand, "gt": text > operand}[op]


class Admin:
    """The signed-in operator: a Factory-Admin."""

    subject = "id-operator"
    username = "operator"

    def client_roles(self) -> list[str]:
        return ["Factory-Admin"]

    def realm_roles(self) -> list[str]:
        return []

    def token(self) -> str:
        return TOKEN


class AdminSession:
    """A signed-in Factory-Admin: may read and change the factory's data. Every request is theirs."""

    enabled = True
    client_id = "scorpio"
    https = False
    session_cookie = "xana_session"

    def resolve(self, cookie, active=True) -> Admin:
        return Admin()

    def may_write_data(self) -> bool:
        return True

    def write_role(self) -> str:
        return "Factory-Admin on client scorpio"

    def status(self) -> dict:
        return {"user": {"username": "operator"}}


class AsTheUi:
    """Every request comes from the UI, which sends its request header on changes."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            scope = {**scope, "headers": [*scope["headers"], (b"x-xana-request", b"1")]}
        await self._app(scope, receive, send)


def app_with(broker=None, rows=None, token=lambda: TOKEN, contexts=None, resolver=None, **settings) -> FastAPI:
    app = FastAPI()
    app.state.session = AdminSession()
    values = {"ngsi_url": "http://broker.test:9090", "pgrest_url": "http://pgrest.test:3000", **settings}
    configured = make_settings(**values)
    app.state.broker = ContextBroker(configured, token, transport=httpx.MockTransport(broker or Broker()))
    app.state.attribute_history = AttributeHistory(configured, token, transport=httpx.MockTransport(rows or Rows()))
    app.state.prefixes = ContextPrefixes(
        configured.ngsi_context_url,
        transport=httpx.MockTransport(contexts or (lambda request: httpx.Response(404))),
        **({"resolver": resolver} if resolver else {}),
    )
    errors.install(app)
    app.add_middleware(AsTheUi)
    app.include_router(ngsi.router)
    return app


def _quoted_list(operand: str) -> list[str]:
    """The values of `("a","b")`, as `quoted` writes them."""
    assert operand.startswith("(") and operand.endswith(")")
    values, current, inside, escaped = [], [], False, False
    for char in operand[1:-1]:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            if inside:
                values.append("".join(current))
                current = []
            inside = not inside
        elif inside:
            current.append(char)
    return values
