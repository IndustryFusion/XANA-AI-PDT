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
"""Only an operator who may change the factory's data reaches the broker with a change."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import errors, ngsi

ID = "urn:ngsi-ld:Machine:m1"
HEADER = {"X-XANA-Request": "1"}
WRITES = [
    ("patch", f"/api/ngsi/entities/{ID}/attrs", {"json": {"a": {"type": "Property", "value": 1}}}),
    ("post", f"/api/ngsi/entities/{ID}/attrs", {"json": {"a": {"type": "Property", "value": 1}}}),
    ("delete", f"/api/ngsi/entities/{ID}/attrs", {"params": {"name": "a"}}),
    ("delete", f"/api/ngsi/entities/{ID}", {}),
    ("post", "/api/ngsi/delete-by-types", {"json": {"types": ["Machine"]}}),
    ("post", "/api/ngsi/import", {"json": [{"id": ID, "type": "Machine"}]}),
]


class Broker:
    """Records every change that reaches it."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        async def call(*args):
            self.calls.append(name)
            return [] if name in ("delete_by_types", "import_entities") else {} if name == "entity" else None

        return call


def app_for(*, enabled=True, writes=False):
    app = FastAPI()

    class Operator:
        subject, username = "id-operator", "operator"

        def client_roles(self):
            return ["Factory-Admin" if writes else "Factory-Reader"]

        def realm_roles(self):
            return []

    class Session:
        """Every request is the signed-in operator's: an administrator, or a reader."""

        client_id = "scorpio"
        https = False
        session_cookie = "xana_session"

        def __init__(self):
            self.enabled = enabled

        def resolve(self, cookie, active=True):
            return Operator()

        def status(self):
            return {"user": {"username": "operator"}}

    app.state.session = Session()
    app.state.broker = Broker()
    errors.install(app)
    app.include_router(ngsi.router)
    return app


@pytest.mark.parametrize(("method", "url", "kwargs"), WRITES)
def test_an_operator_who_may_not_change_the_data_is_refused_before_the_broker(method, url, kwargs):
    app = app_for(writes=False)
    answer = getattr(TestClient(app, headers=HEADER), method)(url, **kwargs)
    assert answer.status_code == 403
    assert answer.json()["error"]["kind"] == "unauthorized"
    assert answer.json()["error"]["message"] == "Only an operator with Factory-Admin on client scorpio can do this."
    assert app.state.broker.calls == []


@pytest.mark.parametrize(("enabled", "writes"), [(True, True), (False, False)])
@pytest.mark.parametrize(("method", "url", "kwargs"), WRITES)
def test_a_factory_admin_or_a_backend_without_sign_in_changes_the_data(method, url, kwargs, enabled, writes):
    app = app_for(enabled=enabled, writes=writes)
    answer = getattr(TestClient(app, headers=HEADER), method)(url, **kwargs)
    assert answer.status_code < 300
    assert len(app.state.broker.calls) == 1


def test_reading_needs_no_write_role():
    app = app_for(writes=False)
    assert TestClient(app).get(f"/api/ngsi/entities/{ID}").status_code == 200
    assert app.state.broker.calls == ["entity"]
