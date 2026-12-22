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
"""The Manuals routes: the realm's documents only, the right key for each call, and who may read and change them."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import KeycloakSession
from app.main import create_app
from app.manuals import MAX_BODY_BYTES
from tests.conftest import make_settings
from tests.manuals_support import FULL_KEY, READ_KEY, SETTINGS, FakeGateway, data_url
from tests.session_support import HEADER, URL, Realm, api_sign_in

OPERATORS: dict[str, dict[str, Any]] = {
    "admin": {"resource_access": {"scorpio": {"roles": ["Factory-Admin"]}}},
    "reader": {"resource_access": {"scorpio": {"roles": ["Factory-Reader"]}}},
    "tenant": {"realm_access": {"roles": ["Tenant-Admin"]}},
    "client-tenant": {"resource_access": {"scorpio": {"roles": ["Tenant-Admin"]}}},
    "nobody": {},
}
MANUAL = "Oil temperature above 60 degrees points to a clogged cooler."


def app_for(gateway: FakeGateway, realm: str = "plant-a", sign_in: bool = True, **settings: Any):
    values = {"llm_provider": "scripted", "keycloak_realm": realm, **SETTINGS, **settings}
    if not sign_in:
        return create_app(make_settings(**values), manuals_transport=httpx.MockTransport(gateway))
    values |= {"keycloak_url": URL, "keycloak_client_id": "scorpio"}
    configured = make_settings(**values)
    session = KeycloakSession(configured, transport=httpx.MockTransport(Realm(**OPERATORS)))
    return create_app(configured, session=session, manuals_transport=httpx.MockTransport(gateway))


def client_as(app, name: str) -> TestClient:
    client = TestClient(app, headers=HEADER)
    answer = api_sign_in(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"]
    return client


def upload(client: TestClient, name: str = "press.pdf", text: str = MANUAL) -> httpx.Response:
    return client.post("/api/manuals", json={"name": name, "data_url": data_url(text)})


# ── Realms ──────────────────────────────────────────────────────────────────


def test_a_document_uploaded_in_one_realm_is_not_seen_in_another():
    gateway = FakeGateway()
    a, b = client_as(app_for(gateway, "plant-a"), "admin"), client_as(app_for(gateway, "plant-b"), "admin")
    assert upload(a).status_code == 202
    assert [d["name"] for d in a.get("/api/manuals").json()] == ["press.pdf"]
    assert b.get("/api/manuals").json() == []
    assert a.post("/api/manuals/search", json={"text": "oil temperature"}).json()[0]["document"] == "press.pdf"
    assert b.post("/api/manuals/search", json={"text": "oil temperature"}).json() == []
    assert b.delete("/api/manuals/press.pdf").status_code == 204
    assert [d["name"] for d in a.get("/api/manuals").json()] == ["press.pdf"]


def test_every_call_names_the_deployments_realm_whatever_the_request_says():
    gateway = FakeGateway()
    client = client_as(app_for(gateway, "plant-a"), "admin")
    client.post("/api/manuals", json={"name": "a.pdf", "data_url": data_url("x"), "realm": "plant-b"})
    client.get("/api/manuals?realm=plant-b")
    client.post("/api/manuals/search", json={"text": "oil", "realm": "plant-b"})
    assert gateway.calls and {arguments["realm"] for _, arguments, _ in gateway.calls} == {"plant-a"}
    assert set(gateway.realms) == {"plant-a"}


def test_reads_use_the_read_key_and_changes_the_full_key():
    gateway = FakeGateway()
    client = client_as(app_for(gateway), "admin")
    upload(client)
    client.get("/api/manuals")
    client.post("/api/manuals/search", json={"text": "oil"})
    client.put("/api/manuals/press.pdf/description", json={"description": "Press P-200"})
    client.delete("/api/manuals/press.pdf")
    keys = {tool: key for tool, _, key in gateway.calls}
    assert keys == {
        "ingest_doc_structured_base64": FULL_KEY,
        "list_docs_structured": READ_KEY,
        "search_doc_structured": READ_KEY,
        "describe_doc_structured": FULL_KEY,
        "delete_doc_structured": FULL_KEY,
    }


def test_without_a_read_key_the_full_key_reads():
    gateway = FakeGateway()
    client = client_as(app_for(gateway, rag_gateway_read_key=None), "reader")
    assert client.get("/api/manuals").status_code == 200
    assert gateway.calls[0][2] == FULL_KEY


# ── Who may ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["admin", "tenant"])
def test_factory_admin_and_tenant_superuser_may_change_the_manuals(name):
    client = client_as(app_for(FakeGateway()), name)
    assert upload(client).status_code == 202
    assert client.put("/api/manuals/press.pdf/description", json={"description": "P-200"}).status_code == 204
    assert client.get("/api/manuals").json()[0]["description"] == "P-200"
    assert client.delete("/api/manuals/press.pdf").status_code == 204
    assert client.get("/api/manuals").json() == []


@pytest.mark.parametrize("name", ["reader", "client-tenant", "nobody"])
def test_others_may_not_change_the_manuals(name):
    gateway = FakeGateway()
    gateway.add("plant-a", "press.pdf", MANUAL)
    client = client_as(app_for(gateway), name)
    for answer in (
        upload(client, "b.pdf"),
        client.put("/api/manuals/press.pdf/description", json={"description": "x"}),
        client.delete("/api/manuals/press.pdf"),
    ):
        assert answer.status_code == 403
        assert "Factory-Admin on client scorpio, or the realm role Tenant-Admin" in answer.json()["error"]["message"]
    assert not [c for c in gateway.calls if c[0] != "list_docs_structured"]


@pytest.mark.parametrize("name", ["reader", "admin", "tenant"])
def test_factory_roles_and_tenant_superuser_may_read_and_search(name):
    gateway = FakeGateway()
    gateway.add("plant-a", "press.pdf", MANUAL)
    client = client_as(app_for(gateway), name)
    assert client.get("/api/manuals").status_code == 200
    assert client.post("/api/manuals/search", json={"text": "cooler"}).status_code == 200


@pytest.mark.parametrize("name", ["nobody", "client-tenant"])
def test_without_a_factory_role_or_the_realm_role_nothing_is_read(name):
    gateway = FakeGateway()
    client = client_as(app_for(gateway), name)
    assert client.get("/api/manuals").status_code == 403
    assert client.post("/api/manuals/search", json={"text": "cooler"}).status_code == 403
    assert gateway.calls == []


def test_a_change_needs_the_ui_request_header():
    client = client_as(app_for(FakeGateway()), "admin")
    client.headers.pop("X-XANA-Request")
    assert upload(client).status_code == 403


# ── What the routes answer ───────────────────────────────────────────────────


def test_list_answers_the_ui_fields_with_the_state_of_an_ingestion():
    gateway = FakeGateway(ingest_now=False)
    client = client_as(app_for(gateway), "admin")
    job = upload(client).json()
    assert job["status"] == "queued" and job["name"] == "press.pdf"
    [doc] = client.get("/api/manuals").json()
    assert doc == {
        "name": "press.pdf", "status": "processing", "uploaded_at": "2026-12-19T10:00:00+00:00", "chunks": 0,
        "description": "", "error": None, "job_id": job["job_id"], "progress": 0.25,
        "stage": "embedding", "stage_since": "2026-12-19T10:01:00+00:00", "processed": 1, "total": 4,
    }  # fmt: skip
    assert client.get(f"/api/manuals/jobs/{job['job_id']}").json()["status"] == "processing"
    gateway.finish("plant-a", "press.pdf")
    done = client.get(f"/api/manuals/jobs/{job['job_id']}").json()
    assert (done["status"], done["progress"], done["chunks"]) == ("done", 1.0, 4)
    assert done["stage"] is None and done["processed"] is None
    assert client.get("/api/manuals").json()[0]["status"] == "done"


@pytest.mark.parametrize(
    "progress,expected",
    [
        (None, ("queued", None, None, None)),
        (
            {"stage": "parsing", "since": "2026-12-19T10:00:00+00:00"},
            ("parsing", "2026-12-19T10:00:00+00:00", None, None),
        ),
        ({"stage": "describing", "since": "t"}, ("describing", "t", None, None)),
        ({"stage": "embedding", "done": 45, "total": 99, "since": "t"}, ("embedding", "t", 45, 99)),
        ({"stage": "something new"}, ("queued", None, None, None)),
    ],
)
def test_a_running_ingestion_says_its_stage_since_when_and_its_count(progress, expected):
    gateway = FakeGateway()
    gateway.add("plant-a", "a.pdf", "text")
    gateway.realms["plant-a"]["a.pdf"] |= {"status": "processing", "progress": progress}
    [doc] = client_as(app_for(gateway), "reader").get("/api/manuals").json()
    assert (doc["stage"], doc["stage_since"], doc["processed"], doc["total"]) == expected


def test_the_same_content_again_is_not_ingested_twice():
    gateway = FakeGateway(ingest_now=False)
    client = client_as(app_for(gateway), "admin")
    upload(client)
    again = upload(client, "copy.pdf")
    assert again.status_code == 409 and "being ingested" in again.json()["error"]["message"]
    gateway.finish("plant-a", "press.pdf")
    assert upload(client, "copy.pdf").json() == {"job_id": again_job(gateway), "name": "press.pdf", "status": "done"}


def again_job(gateway: FakeGateway) -> str:
    return gateway.realms["plant-a"]["press.pdf"]["job_id"]


def test_an_unknown_job_or_document_is_not_found():
    client = client_as(app_for(FakeGateway()), "admin")
    assert client.get("/api/manuals/jobs/nope").status_code == 404
    assert client.put("/api/manuals/nope.pdf/description", json={"description": "x"}).status_code == 404


@pytest.mark.parametrize(
    "data,reason",
    [("data:application/pdf;base64,!!", "not valid base64"), ("data:application/pdf;base64,", "empty")],
)
def test_an_unusable_upload_is_refused_before_the_gateway(data, reason):
    gateway = FakeGateway()
    client = client_as(app_for(gateway), "admin")
    answer = client.post("/api/manuals", json={"name": "a.pdf", "data_url": data})
    assert answer.status_code == 422 and reason in answer.json()["error"]["message"]
    assert gateway.calls == []


CUBE = "Installationsanleitung CUBE.pdf"


def test_a_file_over_the_limit_is_refused_naming_the_file_and_the_limit(monkeypatch):
    monkeypatch.setattr("app.manuals.MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    gateway = FakeGateway()
    client = client_as(app_for(gateway), "admin")
    answer = upload(client, CUBE, text="x" * (10 * 1024 * 1024 + 1))
    assert answer.status_code == 422
    assert answer.json()["error"]["message"] == f"{CUBE} is too large: a document may have at most 10 MB."
    assert gateway.calls == []
    assert upload(client, CUBE, text="x" * (10 * 1024 * 1024)).status_code == 202


def test_a_manual_above_the_kms_package_limit_and_under_its_own_is_uploaded(monkeypatch):
    monkeypatch.setattr("app.kms.MAX_PACKAGE_BYTES", 1024)
    monkeypatch.setattr("app.manuals.MAX_UPLOAD_BYTES", 4096)
    client = client_as(app_for(FakeGateway()), "admin")
    assert upload(client, CUBE, text="x" * 2048).status_code == 202
    answer = upload(client, "b.pdf", text="y" * 4097)
    assert answer.json()["error"]["message"] == "b.pdf is too large: a document may have at most 0 MB."


def test_a_413_behind_the_backend_is_the_same_refusal_not_a_bad_gateway():
    gateway = FakeGateway()
    gateway.max_body = 1024  # a hop with a smaller limit than the backend's
    client = client_as(app_for(gateway), "admin")
    answer = upload(client, CUBE, text="x" * 4096)
    assert answer.status_code == 422
    assert answer.json()["error"]["message"] == f"{CUBE} is too large: a document may have at most 45 MB."
    # Reads go on.
    assert client.get("/api/manuals").status_code == 200


def test_search_answers_passages_with_their_place():
    gateway = FakeGateway()
    gateway.add("plant-a", "press.pdf", MANUAL)
    client = client_as(app_for(gateway), "reader")
    [hit] = client.post("/api/manuals/search", json={"text": "clogged cooler"}).json()
    assert hit == {"document": "press.pdf", "location": "p. 1, 1 Intro", "text": MANUAL, "score": 0.2}


# ── Without the tool ────────────────────────────────────────────────────────


def test_without_a_gateway_the_routes_say_so_and_the_check_is_not_configured():
    app = app_for(FakeGateway(), sign_in=False, rag_gateway_url=None)
    with TestClient(app, headers=HEADER) as client:
        answer = client.get("/api/manuals")
        assert answer.status_code == 503 and "RAG_GATEWAY_URL" in answer.json()["error"]["message"]
    assert app.state.manuals.source is None


def test_an_unreachable_gateway_is_a_bad_gateway_without_its_address():
    gateway = FakeGateway()
    gateway.down = True
    with TestClient(app_for(gateway, sign_in=False), headers=HEADER) as client:
        answer = client.get("/api/manuals")
    assert answer.status_code == 502
    assert "not reachable" in answer.json()["error"]["message"] and "rag-tool-mcp" not in answer.text


async def test_the_health_check_counts_the_ready_documents_of_the_realm():
    gateway = FakeGateway()
    gateway.add("plant-a", "a.pdf", "one")
    gateway.add("plant-b", "b.pdf", "two")
    gateway.add("plant-a", "c.pdf", "three")
    assert await app_for(gateway, sign_in=False).state.manuals.health() == ("ok", "2 documents ready in realm plant-a")
    gateway.down = True
    status, detail = await app_for(gateway, sign_in=False).state.manuals.health()
    assert status == "error" and "not reachable" in detail


async def test_the_documents_check_returns_to_ok_once_the_tool_answers_again():
    gateway = FakeGateway()
    health = app_for(gateway, sign_in=False).state.health
    gateway.down = True
    failed = next(c for c in (await health.report(fresh=True))["checks"] if c["id"] == "manuals")
    gateway.down = False
    again = next(c for c in (await health.report(fresh=True))["checks"] if c["id"] == "manuals")
    assert failed["status"] == "error" and again["status"] == "ok"


def test_the_keys_are_redacted():
    redactor = make_settings(llm_provider="scripted", **SETTINGS).redactor()
    assert FULL_KEY not in redactor(f"key {FULL_KEY} and {READ_KEY}")
    assert READ_KEY not in redactor(f"key {FULL_KEY} and {READ_KEY}")


# ── The RAG tool's models on the health page ────────────────────────────────


async def test_the_health_report_lists_the_rag_models_apart_from_the_agents():
    gateway = FakeGateway()
    report = await app_for(gateway, sign_in=False).state.health.report(fresh=True)
    roles = [(m["role"], m["name"], m["provider"], m["available"]) for m in report["models"]]
    assert roles[0][0] == "agent"
    assert roles[1:] == [("rag_embedding", "bge-m3", "ollama", True), ("rag_vlm", "gemma4", "ollama", True)]
    check = next(c for c in report["checks"] if c["id"] == "manuals")
    assert check["status"] == "ok"


async def test_a_missing_rag_model_degrades_the_documents_check_naming_it():
    gateway = FakeGateway()
    gateway.models = {
        **gateway.models,
        "vlm": {"provider": "ollama", "model": "gemma4", "available": False},
        "reranker": {"enabled": True, "provider": "tei", "model": "bge-reranker", "available": False},
    }
    report = await app_for(gateway, sign_in=False).state.health.report(fresh=True)
    check = next(c for c in report["checks"] if c["id"] == "manuals")
    assert check["status"] == "degraded"
    assert "gemma4 (figures and descriptions)" in check["detail"] and "bge-reranker" not in check["detail"]
    assert ("rag_reranker", "bge-reranker", False) in [(m["role"], m["name"], m["available"]) for m in report["models"]]


async def test_an_endpoint_without_a_model_list_is_unknown_not_missing():
    gateway = FakeGateway()
    gateway.models = {**gateway.models, "embedding": {"provider": "ovms", "model": "qwen3-emb", "available": None}}
    report = await app_for(gateway, sign_in=False).state.health.report(fresh=True)
    assert next(c for c in report["checks"] if c["id"] == "manuals")["status"] == "ok"
    assert {"name": "qwen3-emb", "role": "rag_embedding", "provider": "ovms", "available": None} in report["models"]


async def test_without_the_tool_only_the_agents_model_is_listed():
    report = await app_for(FakeGateway(), sign_in=False, rag_gateway_url=None).state.health.report(fresh=True)
    assert [m["role"] for m in report["models"]] == ["agent"]


def test_the_test_search_asks_for_the_chosen_number_of_passages():
    gateway = FakeGateway()
    gateway.add("plant-a", "press.pdf", MANUAL)
    client = client_as(app_for(gateway), "reader")
    assert client.post("/api/manuals/search", json={"text": "cooler", "limit": 3}).status_code == 200
    assert [a["top_k"] for t, a, _ in gateway.calls if t == "search_doc_structured"] == [3]
    for wrong in (0, 21):
        assert client.post("/api/manuals/search", json={"text": "cooler", "limit": wrong}).status_code == 422


# ── The caller before the body ──────────────────────────────────────────────


async def send_counted(
    app, cookie: str | None, size: int, declared: bool, path: str = "/api/manuals"
) -> tuple[int, str, int]:
    """Posts `size` bytes of upload straight to the app, in 1 MiB pieces: its status, body and the bytes it read."""
    read = 0
    chunk = b"x" * (1024 * 1024)

    async def receive():
        nonlocal read
        if read >= size:
            return {"type": "http.request", "body": b"", "more_body": False}
        piece = chunk[: min(len(chunk), size - read)]
        read += len(piece)
        return {"type": "http.request", "body": piece, "more_body": read < size}

    headers = [(b"content-type", b"application/json"), (b"host", b"testserver")]
    headers += [(k.lower().encode(), v.encode()) for k, v in HEADER.items()]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    if declared:
        headers.append((b"content-length", str(size).encode()))
    scope = {"type": "http", "method": "POST", "path": path, "raw_path": path.encode(),
             "query_string": b"", "headers": headers, "scheme": "http", "server": ("testserver", 80),
             "client": ("127.0.0.1", 1), "http_version": "1.1", "root_path": ""}  # fmt: skip
    answer: dict = {}

    async def send(message):
        if message["type"] == "http.response.start":
            answer["status"] = message["status"]
        elif message["type"] == "http.response.body":
            answer["body"] = answer.get("body", b"") + message.get("body", b"")

    await app(scope, receive, send)
    return answer["status"], answer.get("body", b"").decode(), read


def counted_as(name: str, size: int, declared: bool) -> tuple[int, str, int, FakeGateway]:
    """`send_counted` as `name`, on the test client's own event loop, where the app runs."""
    gateway = FakeGateway()
    app = app_for(gateway)
    with TestClient(app, headers=HEADER) as client:
        assert api_sign_in(client, name).status_code == 302
        cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
        status, body, read = client.portal.call(send_counted, app, cookie, size, declared)
    return status, body, read, gateway


def test_a_caller_who_may_not_change_the_documents_makes_the_backend_read_nothing():
    status, _, read, gateway = counted_as("reader", 60 * 1024 * 1024, declared=True)
    assert status == 403 and read == 0 and gateway.calls == []


def test_a_declared_length_above_the_limit_is_refused_unread():
    status, body, read, gateway = counted_as("admin", 70 * 1024 * 1024, declared=True)
    assert status == 413 and "at most 45 MB" in body and read == 0 and gateway.calls == []


def test_a_body_that_grows_past_the_limit_stops_being_read():
    status, body, read, gateway = counted_as("admin", 90 * 1024 * 1024, declared=False)
    assert status == 413 and "at most 45 MB" in body and gateway.calls == []
    assert read <= MAX_BODY_BYTES + 1024 * 1024


def test_an_upload_that_is_no_json_object_with_name_and_data_url_is_refused():
    client = client_as(app_for(FakeGateway()), "admin")
    answer = client.post("/api/manuals", content=b'{"name": "a.pdf"}', headers={"content-type": "application/json"})
    assert answer.status_code == 422 and "file name and a data URL" in answer.json()["error"]["message"]


def test_an_upload_that_is_no_json_at_all_is_refused_too():
    client = client_as(app_for(FakeGateway()), "admin")
    answer = client.post("/api/manuals", content=b"not json", headers={"content-type": "application/json"})
    assert answer.status_code == 422 and "file name and a data URL" in answer.json()["error"]["message"]
