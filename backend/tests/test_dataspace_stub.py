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
"""The dataspace gateway stub of the end-to-end tests keeps the protocol's rules (protocol.md)."""

import threading
from http.server import ThreadingHTTPServer

import httpx
import pytest

from sample_data import dataspace_stub
from sample_data.dataspace_stub import BUILDER, FACTORY, SECRET, TOKEN_PATH


@pytest.fixture
def stub():
    dataspace_stub.SPACE = dataspace_stub.Space()
    server = ThreadingHTTPServer(("127.0.0.1", 0), dataspace_stub.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    token = httpx.post(
        url + TOKEN_PATH, data={"grant_type": "client_credentials", "client_id": FACTORY, "client_secret": SECRET}
    ).json()["access_token"]
    client = httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"})
    yield client
    server.shutdown()


def send(stub, performative, conversation=None, **fields):
    return stub.post(
        "/outbox/messages",
        json={"receiver_participant": BUILDER, "performative": performative, "conversation_id": conversation, **fields},
    )


def test_a_wrong_secret_gets_no_token(stub):
    answer = httpx.post(str(stub.base_url) + TOKEN_PATH, data={"client_id": FACTORY, "client_secret": "no"})
    assert answer.status_code == 401


def test_a_support_request_opens_a_conversation_and_the_builder_answers(stub):
    first = send(stub, "request", payload={"text": "Please help"}).json()
    assert first["conversation_state"] == "OPEN"
    conversation = stub.get("/outbox/messages/" + first["message_id"]).json()["conversation_id"]
    reply = stub.post(
        "/_stub/deliver", json={"performative": "inform", "text": "We look into it", "in_reply_to": first["message_id"]}
    )
    assert reply.status_code == 201
    inbox = stub.get("/inbox/messages", params={"status": "received"}).json()
    assert [m["payload"]["text"] for m in inbox] == ["We look into it"]
    found = stub.get(f"/conversations/{conversation}").json()
    assert found["state"] == "OPEN" and found["outstanding_requests"] == []


def test_while_the_builder_escalated_only_it_closes_or_deescalates(stub):
    conversation = stub.get("/outbox/messages/" + send(stub, "request").json()["message_id"]).json()["conversation_id"]
    assert stub.post("/_stub/deliver", json={"performative": "escalate"}).status_code == 201
    refused = send(stub, "close", conversation, outcome="resolved")
    assert refused.status_code == 409 and refused.json()["reason"] == "not_escalator"
    assert send(stub, "deescalate", conversation).json()["reason"] == "not_escalator"
    assert send(stub, "inform", conversation, payload={"text": "ok"}).status_code == 202
    assert stub.post("/_stub/deliver", json={"performative": "close", "outcome": "resolved"}).status_code == 201
    assert stub.get(f"/conversations/{conversation}").json()["state"] == "CLOSED_RESOLVED"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"performative": "close"}, 422),  # close needs an outcome
        ({"performative": "cancel"}, 422),  # cancel needs in_reply_to
        ({"performative": "deescalate"}, 409),  # nothing escalated
        ({"performative": "close", "outcome": "escalated"}, 409),  # escalate first
    ],
)
def test_the_validity_and_state_rules(stub, body, status):
    conversation = stub.get("/outbox/messages/" + send(stub, "request").json()["message_id"]).json()["conversation_id"]
    assert send(stub, conversation=conversation, **body).status_code == status


def test_a_closed_conversation_refuses_more(stub):
    conversation = stub.get("/outbox/messages/" + send(stub, "request").json()["message_id"]).json()["conversation_id"]
    assert send(stub, "close", conversation, outcome="withdrawn").status_code == 202
    assert send(stub, "inform", conversation).json()["reason"] == "conversation_closed"
    assert send(stub, "reopen", conversation).status_code == 202


def test_the_builder_cannot_answer_before_anything_was_sent(stub):
    assert stub.post("/_stub/deliver", json={"performative": "inform"}).status_code == 409


def test_an_approved_capability_is_reported_until_it_is_reset(stub):
    def access():
        return {c["capability"]: c["status"] for c in stub.get("/capabilities/access", params={"consumer": "b"}).json()}

    body = {"consumer_id": "b", "capability": "twin:adjacents"}
    assert access()["twin:adjacents"] == "on-request"
    assert stub.post("/capabilities/policy", json={**body, "action": "approve"}).json()["status"] == "approved"
    assert access()["twin:adjacents"] == "approved"
    stub.post("/capabilities/policy", json={**body, "action": "reset"})
    assert access()["twin:adjacents"] == "on-request"
