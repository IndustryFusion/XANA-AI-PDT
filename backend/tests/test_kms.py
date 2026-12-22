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
"""KMS packages: identity, the deployer's Job contract, progress, the record and the package server."""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import io
import json
import logging
import time
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import kms as kms_module
from app.api import errors, kms
from app.auth import KeycloakSession
from app.errors import Refused
from app.kms import MAX_UPLOAD_BODY_BYTES, KmsService, MemoryKmsStore, decode_data_url, identify, parse_steps
from app.streaming import KubeReader
from tests.conftest import make_settings
from tests.session_support import ADMIN, HEADER, READER, URL, Realm, api_sign_in
from tests.test_manuals import send_counted

KUBE = "https://kube.test"
BASE = "http://xana-pdt-backend.xana-pdt.svc.cluster.local:8000"
DEPLOYER = "system:serviceaccount:iff:kms-deployer"


def package(name="example", version="1.0.0", fmt=1, *, tamper=False, without=(), extra=None) -> bytes:
    members = {
        "kms.yaml": f"name: {name}\nversion: {version}\nformat: {fmt}\n",
        "knowledge.ttl": "@prefix ex: <urn:ex:> .\n",
        "shacl.ttl": "@prefix sh: <http://www.w3.org/ns/shacl#> .\n",
    }
    members.update(extra or {})
    for path in without:
        members.pop(path)
    sums = "".join(f"{hashlib.sha256(c.encode()).hexdigest()}  {p}\n" for p, c in sorted(members.items()))
    if tamper:
        members["shacl.ttl"] += "# changed\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path, content in members.items():
            z.writestr(path, content)
        z.writestr("SHA256SUMS", sums)
    return out.getvalue()


def digest_of(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "sha256:" + hashlib.sha256(z.read("SHA256SUMS")).hexdigest()


def data_url(data: bytes) -> str:
    return "data:application/zip;base64," + base64.b64encode(data).decode()


TEMPLATE = {
    "apiVersion": "batch/v1",
    "kind": "Job",
    "metadata": {"name": "TEMPLATE", "namespace": "iff", "labels": {"app": "kms-deployer"}},
    "spec": {
        "backoffLimit": 0,
        "template": {
            "metadata": {"labels": {"app": "kms-deployer"}},
            "spec": {
                "serviceAccountName": "kms-deployer",
                "restartPolicy": "Never",
                "containers": [
                    {
                        "name": "kms-deployer",
                        "image": "registry.test/kms-deployer:v1",
                        "command": ["python3", "-m", "kms_deployer.main"],
                        "env": [
                            {"name": "HELMFILE_ENVIRONMENT", "value": "default"},
                            {"name": "PACKAGE_TOKEN_FILE", "value": "/var/run/secrets/kms-deployer/token"},
                        ],
                    }
                ],
            },
        },
    },
}


class Session:
    def __init__(self, roles=("kms-admin",), client_roles=(), user="alex", enabled=True):
        self.enabled = enabled
        self.client_id = "scorpio"
        self._claims = (
            {
                "preferred_username": user,
                "realm_access": {"roles": list(roles)},
                "resource_access": {"scorpio": {"roles": list(client_roles)}},
            }
            if user
            else {}
        )

    def token(self):
        return "token" if self._claims else None

    def claims(self):
        return self._claims


class Kube:
    """The platform namespace as the backend's service account sees it, with the deployer installed."""

    def __init__(self):
        self.configmaps = {
            "kms-deployer-job": {"data": {"job.json": json.dumps(TEMPLATE)}},
            "shacl-validation-fingerprint": {
                "data": {
                    "package.name": "example",
                    "package.version": "0.9.0",
                    "package.digest": "sha256:" + "a" * 64,
                    "job": "6f43af34fba38e655d1e60e0fa96f6eb",
                    "fingerprint": "f" * 64,
                }
            },
        }
        self.leases = {"kms-deployer-validation": {"spec": {}}, "kms-deployer-model": {"spec": {}}}
        self.jobs: list[dict] = []
        self.pods: dict[str, dict] = {}
        self.logs: dict[str, str] = {}
        self.refuse_jobs = False
        self.forbid_reads = False
        # Verify Jobs, kept apart from the others; finished as verified at once unless a test watches them.
        self.verifies: list[dict] = []
        self.auto_verify = True
        self.reviews: list[dict] = []
        self.requests: list[httpx.Request] = []

    def finish(self, job, exit_code, result, log=""):
        pod = f"{job}-abcde"
        self.pods[job] = {
            "metadata": {"name": pod, "creationTimestamp": "2026-12-07T18:00:00Z"},
            "status": {
                "phase": "Succeeded" if exit_code == 0 else "Failed",
                "containerStatuses": [
                    {"state": {"terminated": {"exitCode": exit_code, "message": json.dumps(result)}}}
                ],
            },
        }
        self.logs[pod] = log + f"kms-deployer result: {json.dumps(result)}\n"

    def run(self, job, log):
        pod = f"{job}-abcde"
        self.pods[job] = {
            "metadata": {"name": pod, "creationTimestamp": "2026-12-07T18:00:00Z"},
            "status": {"phase": "Running", "containerStatuses": [{"state": {"running": {}}}]},
        }
        self.logs[pod] = log

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        parts = path.strip("/").split("/")
        if path == "/apis/authentication.k8s.io/v1/tokenreviews" and request.method == "POST":
            body = json.loads(request.content)
            self.reviews.append(body)
            token = body["spec"]["token"]
            audiences = body["spec"].get("audiences", [])
            known = {"deployer-token": DEPLOYER, "other-token": "system:serviceaccount:iff:someone"}
            user = known.get(token)
            status = {"authenticated": bool(user)}
            if user:
                status.update(user={"username": user}, audiences=[a for a in audiences if a == "kms-deployer-package"])
            return httpx.Response(201, json={"status": status})
        if parts[:4] == ["api", "v1", "namespaces", "iff"] and parts[4] == "configmaps":
            if self.forbid_reads:
                return httpx.Response(403, json={"kind": "Status", "reason": "Forbidden"})
            found = self.configmaps.get(parts[5])
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={"kind": "Status"})
        if parts[:5] == ["apis", "coordination.k8s.io", "v1", "namespaces", "iff"]:
            found = self.leases.get(parts[6])
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={})
        if path == "/apis/batch/v1/namespaces/iff/jobs" and request.method == "POST":
            if self.refuse_jobs:
                return httpx.Response(403, json={"kind": "Status", "reason": "Forbidden"})
            body = json.loads(request.content)
            env = {e["name"]: e.get("value") for e in body["spec"]["template"]["spec"]["containers"][0].get("env", [])}
            if env.get("ACTION") == "verify":
                self.verifies.append(body)
                if self.auto_verify:
                    verified = {"contract": 1, "outcome": "succeeded", "verification": {"sdk": {"id": "0" * 16}}}
                    self.finish(body["metadata"]["name"], 0, verified)
            else:
                self.jobs.append(body)
            return httpx.Response(201, json=body)
        if path == "/api/v1/namespaces/iff/pods" and request.method == "GET":
            job = request.url.params["labelSelector"].removeprefix("job-name=")
            return httpx.Response(200, json={"items": [self.pods[job]] if job in self.pods else []})
        if len(parts) == 7 and parts[4] == "pods" and parts[6] == "log":
            return httpx.Response(200, text=self.logs.get(parts[5], ""))
        return httpx.Response(404, json={"kind": "Status"})


@pytest.fixture
def token_dir(tmp_path):
    (tmp_path / "token").write_text("sa-token")
    return tmp_path


def make(kube=None, session=None, token_dir=None, enabled=True, store=None, **overrides):
    s = make_settings(kms_deploy_enabled=enabled, kms_package_base_url=BASE, platform_namespace="iff", **overrides)
    reader = KubeReader(
        s, api_url=KUBE, token_dir=token_dir, transport=httpx.MockTransport(kube or Kube()), verify=False
    )
    return KmsService(s, store or MemoryKmsStore(), session or Session(), reader)


def client(service) -> TestClient:
    app = FastAPI()
    app.state.kms = service
    errors.install(app)
    app.include_router(kms.router)
    app.include_router(kms.internal)
    return TestClient(app)


# Package identity


def test_identify_name_version_and_digest():
    data = package()
    found = identify(data)
    assert (found["name"], found["version"], found["format"]) == ("example", "1.0.0", 1)
    assert found["digest"] == digest_of(data)
    assert found["size"] == len(data)


def test_same_content_same_digest_whatever_the_order():
    assert identify(package())["digest"] == identify(package(extra={}))["digest"]
    assert identify(package())["digest"] != identify(package(version="1.0.1"))["digest"]


@pytest.mark.parametrize(
    ("data", "words"),
    [
        (b"not a zip", "not a zip archive"),
        (package(without=("kms.yaml",)), "kms.yaml"),
        (package(tamper=True), "shacl.ttl"),
        (package(fmt=2), "format 2"),
        (package(version="one"), "version"),
        (package(name="bad name!"), "name"),
    ],
)
def test_invalid_packages_are_refused_with_the_reason(data, words):
    with pytest.raises(Refused) as caught:
        identify(data)
    assert caught.value.kind == "invalid"
    assert words in caught.value.message


def test_a_zip_without_sums_is_refused():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("kms.yaml", "name: example\nversion: 1.0.0\nformat: 1\n")
    with pytest.raises(Refused, match="SHA256SUMS"):
        identify(out.getvalue())


def test_an_entry_missing_from_the_sums_is_refused():
    data = package()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as z:
        for info in src.infolist():
            z.writestr(info.filename, src.read(info.filename))
        z.writestr("extra.ttl", "x")
    with pytest.raises(Refused, match="extra.ttl"):
        identify(out.getvalue())


def test_an_entry_the_sums_list_but_the_archive_lacks_is_refused():
    data = package()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as z:
        for info in src.infolist():
            if info.filename != "shacl.ttl":
                z.writestr(info.filename, src.read(info.filename))
    with pytest.raises(Refused) as caught:
        identify(out.getvalue())
    assert caught.value.kind == "invalid"
    assert caught.value.message == "SHA256SUMS lists shacl.ttl, which the archive does not hold."


def test_an_upload_above_the_size_limit_is_refused(monkeypatch):
    monkeypatch.setattr(kms_module, "MAX_PACKAGE_BYTES", 2 * 1024 * 1024)
    assert len(decode_data_url(data_url(b"x" * (2 * 1024 * 1024)))) == 2 * 1024 * 1024
    with pytest.raises(Refused) as caught:
        decode_data_url(data_url(b"x" * (2 * 1024 * 1024 + 1)))
    assert caught.value.kind == "invalid"
    assert caught.value.message == "The package is larger than 2 MB."


def test_the_upload_limit_is_40_mb():
    assert kms_module.MAX_PACKAGE_BYTES == 40 * 1024 * 1024


# The state and who may


def test_disabled_reads_nothing(token_dir):
    kube = Kube()
    answer = client(make(kube=kube, token_dir=token_dir, enabled=False)).get("/api/kms").json()
    assert answer == {"enabled": False}
    assert not kube.requests


def test_state_targets_packages_and_role(token_dir):
    answer = client(make(token_dir=token_dir)).get("/api/kms").json()
    assert answer["enabled"] is True
    assert answer["may_deploy"] is True and answer["role"] == "kms-admin"
    assert answer["may_import"] is True and answer["import_roles"] == ["Factory-Admin", "kms-admin"]
    # The model is imported, not deployed: only the validation holds a package.
    [validation] = answer["targets"]
    assert validation["target"] == "validation"
    assert validation["deployed"] == {"name": "example", "version": "0.9.0", "digest": "sha256:" + "a" * 64}
    assert validation["busy"] is None
    assert answer["packages"] == [] and answer["actions"] == []


def test_a_held_lease_shows_busy(token_dir):
    kube = Kube()
    kube.leases["kms-deployer-validation"] = {
        "spec": {"holderIdentity": "job-a/pod-a", "renewTime": "2099-01-01T00:00:00.000000Z"}
    }
    validation = client(make(kube=kube, token_dir=token_dir)).get("/api/kms").json()["targets"][0]
    assert validation["busy"] == {"holder": "job-a/pod-a", "since": "2099-01-01T00:00:00.000000Z"}


def test_an_expired_lease_is_not_busy(token_dir):
    kube = Kube()
    kube.leases["kms-deployer-validation"] = {
        "spec": {
            "holderIdentity": "job-a/pod-a",
            "renewTime": "2020-01-01T00:00:00.000000Z",
            "leaseDurationSeconds": 60,
        }
    }
    assert client(make(kube=kube, token_dir=token_dir)).get("/api/kms").json()["targets"][0]["busy"] is None


@pytest.mark.parametrize(
    ("session", "may_deploy", "may_import"),
    [
        (Session(), True, True),
        (Session(roles=(), client_roles=("kms-admin",)), True, True),
        (Session(roles=(), client_roles=("Factory-Admin",)), False, True),
        (Session(roles=("Factory-Admin",)), False, True),
        (Session(roles=("Factory-Viewer",)), False, False),
        (Session(user=None), False, False),
        (Session(enabled=False), False, False),
    ],
)
def test_who_may_deploy_and_import(token_dir, session, may_deploy, may_import):
    answer = client(make(session=session, token_dir=token_dir)).get("/api/kms").json()
    assert (answer["may_deploy"], answer["may_import"]) == (may_deploy, may_import)


def test_unreadable_state_is_named(tmp_path):
    answer = client(make(token_dir=tmp_path / "none")).get("/api/kms").json()
    assert answer["targets"][0]["deployed"] is None
    assert any("outside a cluster" in p for p in answer["problems"])


# Upload


def test_upload_lists_the_package_once(token_dir):
    c = client(make(token_dir=token_dir))
    data = package()
    first = c.post("/api/kms/packages", json={"name": "example-1.0.0.kms.zip", "data_url": data_url(data)})
    assert first.status_code == 200
    assert first.json()["digest"] == digest_of(data)
    c.post("/api/kms/packages", json={"name": "again.kms.zip", "data_url": data_url(data)})
    packages = c.get("/api/kms").json()["packages"]
    assert [(p["name"], p["version"], p["digest"], p["uploaded_by"]) for p in packages] == [
        ("example", "1.0.0", digest_of(data), "alex")
    ]
    assert "content" not in packages[0]


def test_upload_refused_without_the_role(token_dir):
    store = MemoryKmsStore()
    c = client(make(token_dir=token_dir, session=Session(roles=()), store=store))
    response = c.post("/api/kms/packages", json={"name": "x.kms.zip", "data_url": data_url(package())})
    assert response.status_code == 403
    assert "Factory-Admin or kms-admin" in response.json()["error"]["message"]
    assert store.uploads == {}


def test_a_factory_admin_may_upload(token_dir):
    c = client(make(token_dir=token_dir, session=Session(roles=(), client_roles=("Factory-Admin",))))
    response = c.post("/api/kms/packages", json={"name": "x.kms.zip", "data_url": data_url(package())})
    assert response.status_code == 200


def test_upload_of_garbage_is_invalid(token_dir):
    response = client(make(token_dir=token_dir)).post(
        "/api/kms/packages", json={"name": "x.kms.zip", "data_url": "data:application/zip;base64,!!!"}
    )
    assert response.status_code == 422


def test_upload_when_disabled_is_refused(token_dir):
    response = client(make(token_dir=token_dir, enabled=False)).post(
        "/api/kms/packages", json={"name": "x.kms.zip", "data_url": data_url(package())}
    )
    assert response.status_code == 409


# Actions


def uploaded(c, data=None) -> str:
    data = data or package()
    return c.post("/api/kms/packages", json={"name": "p.kms.zip", "data_url": data_url(data)}).json()["digest"]


def env_of(job) -> dict:
    return {e["name"]: e.get("value") for e in job["spec"]["template"]["spec"]["containers"][0]["env"]}


def test_deploy_creates_the_job_from_the_template(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    answer = c.post(
        "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": True}
    ).json()
    [job] = kube.jobs
    name = job["metadata"]["name"]
    assert name == answer["job"] and name.startswith("kms-xana-validation-deploy-") and len(name) <= 63
    # Who asked goes in REQUESTED_BY only: the deployer ignores annotations.
    assert "annotations" not in job["metadata"]
    env = env_of(job)
    assert env["TARGET"] == "validation" and env["ACTION"] == "deploy" and env["DRY_RUN"] == "true"
    assert env["REQUESTED_BY"] == "alex"
    assert env["PACKAGE_SOURCE"] == "url"
    assert env["PACKAGE_URL"] == f"{BASE}/internal/kms/packages/{digest}"
    assert env["PACKAGE_DIGEST"] == digest
    assert env["HELMFILE_ENVIRONMENT"] == "default"
    # Nothing else of the template changes.
    expected = copy.deepcopy(TEMPLATE)
    job["metadata"]["name"] = "TEMPLATE"
    job["spec"]["template"]["spec"]["containers"][0]["env"] = expected["spec"]["template"]["spec"]["containers"][0][
        "env"
    ]
    assert job == expected
    assert answer["state"] == "pending" and answer["requested_by"] == "alex"
    assert answer["package"]["name"] == "example"


def test_undeploy_has_no_package(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy", "dry_run": False})
    env = env_of(kube.jobs[0])
    assert env["TARGET"] == "validation" and env["ACTION"] == "undeploy" and env["DRY_RUN"] == "false"
    assert "PACKAGE_SOURCE" not in env and "PACKAGE_URL" not in env


@pytest.mark.parametrize(
    "body",
    [
        {"target": "flink", "action": "deploy", "digest": "sha256:" + "0" * 64},
        {"target": "model", "action": "replace", "digest": "sha256:" + "0" * 64},
        {"target": "validation", "action": "deploy"},
        {"target": "validation", "action": "deploy", "digest": "sha256:" + "0" * 64},
        {"target": "model", "action": "import"},
        {"target": "model", "action": "deploy", "digest": "sha256:" + "0" * 64},
        {"target": "model", "action": "undeploy"},
        {"target": "validation", "action": "import", "digest": "sha256:" + "0" * 64},
    ],
)
def test_bad_actions_create_nothing(token_dir, body):
    kube = Kube()
    response = client(make(kube=kube, token_dir=token_dir)).post("/api/kms/actions", json=body)
    assert response.status_code in (404, 422)
    assert not kube.jobs


def test_a_deploy_to_the_model_is_invalid(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    jobs = len(kube.jobs)
    response = c.post("/api/kms/actions", json={"target": "model", "action": "deploy", "digest": digest})
    assert response.json()["error"]["kind"] == "invalid"
    assert response.json()["error"]["message"] == "The model can't be asked to deploy."
    assert len(kube.jobs) == jobs


def test_import_starts_the_model_import_with_the_package(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir, session=Session(roles=(), client_roles=("Factory-Admin",))))
    digest = uploaded(c)
    answer = c.post(
        "/api/kms/actions", json={"target": "model", "action": "import", "digest": digest, "dry_run": False}
    ).json()
    [job] = kube.jobs
    assert job["metadata"]["name"].startswith("kms-xana-model-import-")
    env = env_of(job)
    assert (env["TARGET"], env["ACTION"], env["DRY_RUN"]) == ("model", "import", "false")
    assert env["PACKAGE_DIGEST"] == digest and env["PACKAGE_URL"].endswith(digest)
    assert answer["action"] == "import" and answer["package"]["digest"] == digest


def test_a_factory_admin_may_not_touch_the_validation(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir, session=Session(roles=(), client_roles=("Factory-Admin",))))
    response = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"})
    assert response.status_code == 403
    assert "kms-admin" in response.json()["error"]["message"]
    assert not kube.jobs


def test_import_refused_without_either_role(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    digest = uploaded(client(make(kube=kube, token_dir=token_dir, store=store)))
    c = client(make(kube=kube, token_dir=token_dir, store=store, session=Session(roles=("Factory-Viewer",))))
    response = c.post("/api/kms/actions", json={"target": "model", "action": "import", "digest": digest})
    assert response.status_code == 403
    assert "Factory-Admin or kms-admin" in response.json()["error"]["message"]
    assert not kube.jobs


def test_action_refused_without_the_role(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir, session=Session(roles=())))
    response = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"})
    assert response.status_code == 403
    assert not kube.jobs


def test_job_creation_refused_names_the_callers_value(token_dir):
    kube = Kube()
    kube.refuse_jobs = True
    response = client(make(kube=kube, token_dir=token_dir)).post(
        "/api/kms/actions", json={"target": "validation", "action": "undeploy"}
    )
    assert response.status_code == 503
    assert "kmsDeployer.callers" in response.json()["error"]["message"]


def test_no_template_is_unavailable(token_dir):
    kube = Kube()
    del kube.configmaps["kms-deployer-job"]
    response = client(make(kube=kube, token_dir=token_dir)).post(
        "/api/kms/actions", json={"target": "validation", "action": "undeploy"}
    )
    assert response.status_code == 503
    assert "kms-deployer-job" in response.json()["error"]["message"]


LOG = (
    "2026-12-07T18:00:01Z kms-deployer: lease started\n"
    "2026-12-07T18:00:01Z kms-deployer: lease completed\n"
    "2026-12-07T18:00:02Z kms-deployer: fetch started\n"
    "2026-12-07T18:00:03Z kms-deployer: fetch completed\n"
    "kms-deployer: package example 1.0.0 sha256:abc\n"
    "2026-12-07T18:00:03Z kms-deployer: verify started\n"
)


def test_parse_steps():
    steps = parse_steps(LOG + "2026-12-07T18:00:04Z kms-deployer: verify failed: digest differs\n")
    assert steps == [
        {"step": "lease", "status": "completed", "at": "2026-12-07T18:00:01Z", "reason": None},
        {"step": "fetch", "status": "completed", "at": "2026-12-07T18:00:03Z", "reason": None},
        {"step": "verify", "status": "failed", "at": "2026-12-07T18:00:04Z", "reason": "digest differs"},
    ]


def test_progress_while_running_then_the_result(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    digest = uploaded(c)
    job = c.post(
        "/api/kms/actions", json={"target": "model", "action": "import", "digest": digest, "dry_run": True}
    ).json()["job"]
    assert c.get(f"/api/kms/actions/{job}").json()["state"] == "pending"
    kube.run(job, LOG)
    running = c.get(f"/api/kms/actions/{job}").json()
    assert running["state"] == "running"
    assert [s["step"] for s in running["steps"]] == ["lease", "fetch", "verify"]
    assert running["steps"][-1]["status"] == "started"
    assert running["log"][-1] == "2026-12-07T18:00:03Z kms-deployer: verify started"
    result = {
        "contract": 1,
        "target": "model",
        "action": "import",
        "dryRun": True,
        "outcome": "succeeded",
        "package": {"name": "example", "version": "1.0.0", "digest": digest},
        "step": "",
        "message": "",
        "requestedBy": "alex",
        "model": {"entities": 4, "create": 3, "update": 1},
        "truncated": False,
    }
    kube.finish(job, 0, result, LOG + "2026-12-07T18:00:05Z kms-deployer: import completed\n")
    done = c.get(f"/api/kms/actions/{job}").json()
    assert done["state"] == "finished" and done["outcome"] == "succeeded" and done["exit_code"] == 0
    assert done["result"]["model"]["create"] == 3
    assert store.records[job]["outcome"] == "succeeded"
    # The record is complete: read again from it, even when the Job is gone.
    kube.pods.clear()
    again = c.get(f"/api/kms/actions/{job}").json()
    assert again["outcome"] == "succeeded" and again["result"]["model"]["update"] == 1
    record = [a for a in c.get("/api/kms").json()["actions"] if a["action"] != "verify"]
    assert [(a["job"], a["requested_by"], a["outcome"], a["dry_run"]) for a in record] == [
        (job, "alex", "succeeded", True)
    ]


def test_the_state_completes_actions_whose_progress_nobody_read(token_dir):
    # The dialog was closed while the Job ran: the record still learns how it ended.
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    done = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy", "dry_run": False}).json()
    running = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()
    gone = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()
    kube.finish(done["job"], 0, {"contract": 1, "outcome": "succeeded"})
    kube.run(running["job"], LOG)
    actions = {a["job"]: a for a in c.get("/api/kms").json()["actions"]}
    assert (actions[done["job"]]["outcome"], actions[done["job"]]["exit_code"]) == ("succeeded", 0)
    assert actions[done["job"]]["finished_at"]
    assert actions[running["job"]]["outcome"] is None
    # A Job already deleted (its 24 h are over) stays without an outcome; the state still answers.
    assert actions[gone["job"]]["outcome"] is None
    assert store.records[done["job"]]["outcome"] == "succeeded"


def test_the_state_does_not_look_for_jobs_older_than_a_day(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    job = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()["job"]
    store.records[job]["requested_at"] = "2026-01-01T00:00:00+00:00"
    kube.requests.clear()
    [action] = c.get("/api/kms").json()["actions"]
    assert action["outcome"] is None
    assert not [r for r in kube.requests if r.url.path.endswith("/pods")]


@pytest.mark.parametrize(
    ("code", "outcome"), [(1, "failed"), (2, "invalid"), (3, "rejected"), (4, "busy"), (5, "precondition")]
)
def test_exit_codes(token_dir, code, outcome):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    job = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()["job"]
    kube.finish(
        job,
        code,
        {
            "outcome": outcome,
            "step": "lease",
            "message": "held",
            "lease": {"holder": "j/p", "since": "2026-12-07T18:00:00Z"},
        },
    )
    done = c.get(f"/api/kms/actions/{job}").json()
    assert (done["outcome"], done["exit_code"]) == (outcome, code)


def test_result_from_the_last_log_line_when_the_message_is_not_json(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    job = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()["job"]
    kube.finish(job, 0, {"outcome": "succeeded", "validation": {"decision": "unchanged"}})
    kube.pods[job]["status"]["containerStatuses"][0]["state"]["terminated"]["message"] = "cut off"
    assert c.get(f"/api/kms/actions/{job}").json()["result"]["validation"]["decision"] == "unchanged"


def test_an_action_of_someone_else_is_not_found(token_dir):
    assert client(make(token_dir=token_dir)).get("/api/kms/actions/kms-other-1").status_code == 404


# Package server


def serve(c, digest, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return c.get(f"/internal/kms/packages/{digest}", headers=headers)


def test_the_deployer_gets_the_package(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    data = package()
    digest = c.post("/api/kms/packages", json={"name": "p.kms.zip", "data_url": data_url(data)}).json()["digest"]
    response = serve(c, digest, "deployer-token")
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "application/zip"
    assert kube.reviews[-1]["spec"]["audiences"] == ["kms-deployer-package"]


@pytest.mark.parametrize(("token", "status"), [(None, 401), ("other-token", 403), ("unknown", 401)])
def test_anyone_else_gets_nothing(token_dir, token, status):
    c = client(make(token_dir=token_dir))
    digest = uploaded(c)
    response = serve(c, digest, token)
    assert response.status_code == status
    assert response.content[:2] != b"PK"


def test_a_token_for_another_audience_is_refused(token_dir):
    kube = Kube()
    original = kube.__call__

    def other_audience(request):
        response = original(request)
        if request.url.path.endswith("tokenreviews"):
            body = response.json()
            body["status"]["audiences"] = ["other"]
            return httpx.Response(201, json=body)
        return response

    service = make(kube=kube, token_dir=token_dir)
    service._kube._transport = httpx.MockTransport(other_audience)
    c = client(service)
    assert serve(c, uploaded(c), "deployer-token").status_code == 403


def test_an_unknown_package_is_not_found(token_dir):
    c = client(make(token_dir=token_dir))
    assert serve(c, "sha256:" + "0" * 64, "deployer-token").status_code == 404


def test_the_package_server_is_off_when_disabled(token_dir):
    assert (
        serve(client(make(token_dir=token_dir, enabled=False)), "sha256:" + "0" * 64, "deployer-token").status_code
        == 404
    )


def test_the_app_serves_the_routes(block_network):
    from app.main import create_app

    paths = set(create_app(make_settings()).openapi()["paths"])
    assert {"/api/kms", "/api/kms/packages", "/api/kms/actions", "/api/kms/actions/{job}"} <= paths
    assert not [p for p in paths if p.startswith("/internal")]


def test_the_app_watches_the_build_key_while_it_runs(block_network, monkeypatch):
    from app.main import create_app

    rounds = []

    async def counted(self):
        rounds.append(1)

    monkeypatch.setattr(KmsService, "prepare_next", counted)
    app = create_app(make_settings(kms_deploy_enabled=True, kms_prepare_interval_s=0.01))
    with TestClient(app):
        assert app.state.kms._watch is not None
        deadline = time.monotonic() + 5
        while not rounds and time.monotonic() < deadline:  # the first round comes after the interval
            time.sleep(0.01)
    assert app.state.kms._watch is None and rounds


# The record in the memory database


def test_the_postgres_store_keeps_packages_and_actions(fresh_database):
    import asyncio

    from app.kms import PostgresKmsStore
    from app.memory.migrate import Migrator
    from app.memory.store import Database

    url = fresh_database()

    async def run():
        await Migrator(url).apply()
        db = Database(url)
        store = PostgresKmsStore(db)
        data = package()
        found = identify(data)
        stored = await store.add_package(found, data, "alex")
        again = await store.add_package(found, data, "kim")
        assert stored["uploaded_by"] == again["uploaded_by"] == "alex"
        assert [p["digest"] for p in await store.packages()] == [found["digest"]]
        assert await store.content(found["digest"]) == data
        assert await store.content("sha256:" + "0" * 64) is None
        assert await store.package("sha256:" + "0" * 64) is None
        record = {
            "job": "kms-xana-model-deploy-1",
            "target": "model",
            "action": "deploy",
            "dry_run": True,
            "package": {k: found[k] for k in ("name", "version", "digest")},
            "requested_by": "alex",
            "requested_at": "2026-12-07T18:00:00+00:00",
        }
        await store.add_action(record)
        await store.add_action(
            {
                **record,
                "job": "kms-xana-model-undeploy-2",
                "action": "undeploy",
                "package": None,
                "requested_at": "2026-12-07T18:05:00+00:00",
            }
        )
        await store.finish_action("kms-xana-model-deploy-1", "succeeded", 0, {"model": {"create": 1}})
        await store.finish_action("kms-xana-model-deploy-1", "failed", 1, None)  # finished once only
        action = await store.action("kms-xana-model-deploy-1")
        assert (action["outcome"], action["exit_code"], action["result"]) == ("succeeded", 0, {"model": {"create": 1}})
        assert action["package"]["name"] == "example" and action["finished_at"]
        listed = await store.actions(50)
        assert [a["job"] for a in listed] == ["kms-xana-model-undeploy-2", "kms-xana-model-deploy-1"]
        assert listed[0]["package"] is None
        assert await store.action("nope") is None
        # The checks of listed packages, newest first, whatever else the record holds.
        verify = {**record, "target": "package", "action": "verify", "dry_run": False}
        await store.add_action(
            {**verify, "job": "kms-xana-package-verify-3", "requested_at": "2026-12-07T17:00:00+00:00"}
        )
        gone = {"name": "other", "version": "1.0.0", "digest": "sha256:" + "1" * 64}
        await store.add_action({**verify, "job": "kms-xana-package-verify-4", "package": gone})
        assert [a["job"] for a in await store.checks()] == ["kms-xana-package-verify-3"]
        # Removing the package takes its file off the list; the record of its actions stays.
        await store.remove_package(found["digest"])
        assert await store.packages() == []
        assert await store.content(found["digest"]) is None
        assert (await store.action("kms-xana-model-deploy-1"))["package"]["digest"] == found["digest"]
        assert await store.checks() == []
        await db.close()

    asyncio.run(run())


# Removing a package from the list


def test_a_package_is_removed_from_the_list_and_the_removal_is_recorded(token_dir, caplog):
    caplog.set_level(logging.INFO, logger="app.kms")
    store = MemoryKmsStore()
    c = client(make(token_dir=token_dir, store=store))
    digest = uploaded(c)
    response = c.delete(f"/api/kms/packages/{digest}")
    assert response.status_code == 200
    assert response.json()["removed"] == {"name": "example", "version": "1.0.0", "digest": digest}
    state = c.get("/api/kms").json()
    assert state["packages"] == []
    [record] = [a for a in state["actions"] if a["action"] == "remove"]
    assert record["target"] == "package"
    assert record["package"] == {"name": "example", "version": "1.0.0", "digest": digest}
    assert (record["outcome"], record["dry_run"], record["requested_by"]) == ("succeeded", False, "alex")
    assert record["finished_at"]
    assert asyncio.run(store.content(digest)) is None
    assert any(r.getMessage().startswith("kms_package_removed ") for r in caplog.records)


def test_a_factory_admin_may_remove_a_package(token_dir):
    store = MemoryKmsStore()
    admin = client(make(token_dir=token_dir, store=store))
    digest = uploaded(admin)
    factory = client(make(token_dir=token_dir, store=store, session=Session(roles=(), client_roles=("Factory-Admin",))))
    assert factory.delete(f"/api/kms/packages/{digest}").status_code == 200


def test_removing_needs_the_upload_role(token_dir):
    store = MemoryKmsStore()
    digest = uploaded(client(make(token_dir=token_dir, store=store)))
    response = client(make(token_dir=token_dir, store=store, session=Session(roles=()))).delete(
        f"/api/kms/packages/{digest}"
    )
    assert response.status_code == 403
    assert asyncio_package(store, digest) is not None


def asyncio_package(store, digest):
    return asyncio.run(store.package(digest))


def test_the_package_the_validation_runs_is_not_removed(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    digest = uploaded(c)
    kube.configmaps["shacl-validation-fingerprint"]["data"]["package.digest"] = digest
    response = c.delete(f"/api/kms/packages/{digest}")
    assert response.status_code == 409
    assert response.json()["error"]["message"] == (
        "The validation runs example 1.0.0: undeploy it or deploy another package before removing this one."
    )
    assert asyncio_package(store, digest) is not None


def test_a_package_an_action_still_runs_with_is_not_removed(token_dir):
    store = MemoryKmsStore()
    c = client(make(token_dir=token_dir, store=store))
    digest = uploaded(c)
    c.post("/api/kms/actions", json={"target": "model", "action": "import", "digest": digest})
    response = c.delete(f"/api/kms/packages/{digest}")
    assert response.status_code == 409
    assert (
        response.json()["error"]["message"] == "An action with example 1.0.0 has not ended yet: remove it afterwards."
    )


def test_removing_is_refused_when_the_validation_cannot_be_read(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    digest = uploaded(c)
    kube.forbid_reads = True
    response = c.delete(f"/api/kms/packages/{digest}")
    assert response.status_code == 503
    assert asyncio_package(store, digest) is not None


def test_removing_an_unknown_package_is_not_found(token_dir):
    response = client(make(token_dir=token_dir)).delete("/api/kms/packages/sha256:" + "b" * 64)
    assert response.status_code == 404


def test_the_record_keeps_actions_of_a_removed_package(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    digest = uploaded(c)
    job = c.post("/api/kms/actions", json={"target": "model", "action": "import", "digest": digest}).json()["job"]
    kube.finish(job, 0, {"contract": 1, "outcome": "succeeded"})
    c.get(f"/api/kms/actions/{job}")
    assert c.delete(f"/api/kms/packages/{digest}").status_code == 200
    actions = {a["job"]: a for a in c.get("/api/kms").json()["actions"]}
    assert actions[job]["package"]["digest"] == digest


# Verifying a package once, at upload (the deployer's `verify` action)

SDK = "0123456789abcdef"  # the deployer's SDK id: 16 hex of a hash over the SemForge-SDK sources


REJECTED = {
    "contract": 1,
    "target": "package",
    "action": "verify",
    "outcome": "rejected",
    "step": "verify",
    "message": "1 problem: ex:Pump has no sh:NodeShape",
    "verification": {
        "sdk": {"version": "0.1.0", "id": SDK},
        "problems": [{"severity": "error", "message": "ex:Pump has no sh:NodeShape", "file": "shacl.ttl"}],
        "truncated": False,
    },
}


def check_ends(kube, exit_code, result, index=-1):
    """The newest (or the given) verify Job ends with this result."""
    kube.finish(kube.verifies[index]["metadata"]["name"], exit_code, result)


def verify_jobs(kube):
    return kube.verifies


def watching() -> Kube:
    kube = Kube()
    kube.auto_verify = False
    return kube


def listed(c, digest):
    return next(p for p in c.get("/api/kms").json()["packages"] if p["digest"] == digest)


PROBLEMS = [{"severity": "error", "message": "ex:Pump has no sh:NodeShape", "file": "shacl.ttl"}]


def test_an_upload_starts_one_verify_job_and_the_package_is_verifying(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    [job] = verify_jobs(kube)
    env = env_of(job)
    assert (env["TARGET"], env["ACTION"], env["PACKAGE_DIGEST"], env["REQUESTED_BY"]) == (
        "package",
        "verify",
        digest,
        "alex",
    )
    assert env["DRY_RUN"] == "false"  # a dry verify is invalid for the deployer
    assert env["PACKAGE_URL"].endswith(f"/internal/kms/packages/{digest}")
    assert listed(c, digest)["verification"]["status"] == "verifying"
    [record] = [a for a in c.get("/api/kms").json()["actions"] if a["action"] == "verify"]
    assert (record["target"], record["package"]["digest"]) == ("package", digest)
    # The same file again starts no second check.
    uploaded(c)
    assert len(verify_jobs(kube)) == 1


def test_a_verified_package_is_not_verified_again(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    check_ends(kube, 0, {"contract": 1, "outcome": "succeeded", "verification": {"sdk": {"id": SDK}}})
    uploaded(c)
    assert len(verify_jobs(kube)) == 1
    assert listed(c, digest)["verification"] == {
        "status": "verified",
        "sdk": SDK,
        "problems": [],
        "truncated": False,
        "message": None,
    }


def test_a_rejecting_verify_job_rejects_the_package_with_its_problems(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    [job] = verify_jobs(kube)
    result = {
        "contract": 1,
        "target": "package",
        "action": "verify",
        "outcome": "rejected",
        "step": "verify",
        "message": "1 problem: ex:Pump has no sh:NodeShape",
        "verification": {"sdk": {"version": "0.1.0", "id": SDK}, "problems": PROBLEMS, "truncated": False},
    }
    kube.finish(job["metadata"]["name"], 3, result)
    found = listed(c, digest)["verification"]
    assert (found["status"], found["problems"], found["sdk"]) == ("rejected", PROBLEMS, SDK)
    [record] = [a for a in c.get("/api/kms").json()["actions"] if a["action"] == "verify"]
    assert record["outcome"] == "rejected"


def test_a_verdict_stays_however_many_actions_follow(token_dir):
    kube = watching()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    rejected = uploaded(c)
    check_ends(kube, 3, REJECTED)
    verified = uploaded(c, package(version="2.0.0"))
    check_ends(
        kube,
        0,
        {
            **REJECTED,
            "outcome": "succeeded",
            "message": "",
            "verification": {"sdk": {"version": "0.1.0", "id": SDK}, "problems": [], "truncated": False},
        },
    )
    # More than the record's 50 newer actions, none of them a check of these packages.
    for i in range(60):
        job = f"kms-xana-model-import-2026121009{i:04d}-0000"
        asyncio.run(
            store.add_action(
                {
                    "job": job,
                    "target": "model",
                    "action": "import",
                    "dry_run": True,
                    "package": None,
                    "requested_by": "operator",
                    "requested_at": f"2099-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00",
                }
            )
        )
        asyncio.run(store.finish_action(job, "succeeded", 0, {}))
    assert listed(c, rejected)["verification"]["status"] == "rejected"
    assert listed(c, verified)["verification"]["status"] == "verified"
    response = c.post("/api/kms/actions", json={"target": "model", "action": "import", "digest": rejected})
    assert response.status_code == 409


def test_a_rejected_package_is_neither_deployed_nor_imported_but_may_be_removed(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    check_ends(kube, 3, REJECTED)
    for target, action in (("validation", "deploy"), ("model", "import")):
        response = c.post("/api/kms/actions", json={"target": target, "action": action, "digest": digest})
        assert response.status_code == 409
        assert response.json()["error"]["message"] == (
            "example 1.0.0 was rejected by its verification (1 problem): ex:Pump has no sh:NodeShape"
        )
    assert kube.jobs == []
    assert c.delete(f"/api/kms/packages/{digest}").status_code == 200


def test_a_package_still_being_verified_is_not_deployed_yet(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    response = c.post("/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest})
    assert response.status_code == 409
    assert (
        response.json()["error"]["message"] == "example 1.0.0 is still being verified: try again once it is verified."
    )
    # Removing it while it is checked is fine: the check then finds no package and fails.
    assert c.delete(f"/api/kms/packages/{digest}").status_code == 200


def test_a_check_that_could_not_run_leaves_the_package_deployable(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    job = verify_jobs(kube)[0]["metadata"]["name"]
    kube.finish(job, 1, {"contract": 1, "outcome": "failed", "step": "fetch", "message": "no network"})
    found = listed(c, digest)["verification"]
    assert (found["status"], found["message"]) == ("failed", "no network")
    # The deployer's own Job checks an unverified package once itself.
    assert (
        c.post("/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest}).status_code
        == 200
    )


def test_verify_again_is_an_action_for_whoever_may_upload(token_dir):
    kube = watching()
    store = MemoryKmsStore()
    c = client(make(kube=kube, token_dir=token_dir, store=store))
    digest = uploaded(c)
    kube.finish(verify_jobs(kube)[0]["metadata"]["name"], 1, {"contract": 1, "outcome": "failed", "message": "x"})
    c.get("/api/kms")
    factory = client(
        make(kube=kube, token_dir=token_dir, store=store, session=Session(roles=(), client_roles=("Factory-Admin",)))
    )
    answer = factory.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    assert answer.status_code == 200
    assert len(verify_jobs(kube)) == 2
    nobody = client(make(kube=kube, token_dir=token_dir, store=store, session=Session(roles=())))
    refused = nobody.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    assert refused.status_code == 403


def test_an_upload_still_succeeds_when_the_verify_job_cannot_start(token_dir):
    kube = watching()
    kube.refuse_jobs = True
    c = client(make(kube=kube, token_dir=token_dir))
    response = c.post("/api/kms/packages", json={"name": "x.kms.zip", "data_url": data_url(package())})
    assert response.status_code == 200
    verification = response.json()["verification"]
    assert verification["status"] == "unverified"
    assert "refused to start the deployer's Job" in verification["message"]
    assert listed(c, response.json()["digest"])["verification"]["status"] == "unverified"


def test_a_verdict_stays_while_the_package_is_checked_again(token_dir):
    kube = watching()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    check_ends(kube, 3, REJECTED)
    c.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    assert listed(c, digest)["verification"]["status"] == "rejected"
    check_ends(kube, 0, {"contract": 1, "outcome": "succeeded"})
    assert listed(c, digest)["verification"]["status"] == "verified"
    # A check that could not run does not take a verdict back.
    c.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    check_ends(kube, 1, {"contract": 1, "outcome": "failed", "message": "no network"})
    assert listed(c, digest)["verification"]["status"] == "verified"


def test_unreadable_prepared_entries_are_not_ready(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    put_build(c, digest)
    kube.configmaps["kms-deployer-prepared"] = {"data": {"build": KEY, digest[7:]: "not json"}}
    assert listed(c, digest)["preparation"]["status"] == "not_prepared"
    kube.forbid_reads = True
    assert listed(c, digest)["preparation"] == {"status": "not_prepared", "build": None, "message": None}


# Preparing a package at upload: the verify Job also builds it, and deploys fetch that build

KEY = "build-0011aabb"  # the deployer's current build key: opaque, changes with its image or build settings
TGZ = b"\x1f\x8b" + b"built" * 100
DEPLOYER_TOKEN = "deployer-token"  # noqa: S105 - the fake TokenReview's name for the deployer's token


def prepared(kube, build=KEY, **by_digest):
    """The deployer's ConfigMap kms-deployer-prepared: the current `build` key and one entry per package."""
    data = {"build": build} if build else {}
    for digest, entry in by_digest.items():
        data[digest.removeprefix("sha256:")] = json.dumps(
            {"sha256": "0" * 64, "size": len(TGZ), "fingerprint": "e" * 64, **entry}
        )
    kube.configmaps["kms-deployer-prepared"] = {"data": data}


def put_build(c, digest, bearer=DEPLOYER_TOKEN, key=KEY, body=TGZ):
    headers = {"Content-Type": "application/gzip", "X-KMS-Build-Key": key}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    return c.put(f"/internal/kms/packages/{digest}/prepared", content=body, headers=headers)


def get_build(c, digest, bearer=DEPLOYER_TOKEN):
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    return c.get(f"/internal/kms/packages/{digest}/prepared", headers=headers)


def verified_and_built(build=KEY, prepare_message=None):
    return {
        "contract": 1,
        "target": "package",
        "action": "verify",
        "outcome": "succeeded",
        "message": "verified",
        "verification": {"sdk": {"version": "0.1.0", "id": SDK}, "problems": [], "truncated": False},
        "prepared": prepare_message is None,
        "prepareMessage": prepare_message,
        "build": build,
    }


def test_verify_and_deploy_jobs_name_where_the_build_goes(token_dir):
    kube = watching()
    prepared(kube)
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    url = f"{BASE}/internal/kms/packages/{digest}/prepared"
    assert env_of(verify_jobs(kube)[0])["PREPARED_URL"] == url
    kube.finish(verify_jobs(kube)[0]["metadata"]["name"], 0, verified_and_built())
    assert (
        c.post("/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest}).status_code
        == 200
    )
    assert env_of(kube.jobs[-1])["PREPARED_URL"] == url
    # An import needs no build.
    c.post("/api/kms/actions", json={"target": "model", "action": "import", "digest": digest})
    assert "PREPARED_URL" not in env_of(kube.jobs[-1])


def test_the_deployer_puts_its_build_and_gets_it_back(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    assert get_build(c, digest).status_code == 404  # none yet: the deploy builds itself
    assert put_build(c, digest).status_code == 204
    assert kube.reviews[-1]["spec"]["audiences"] == ["kms-deployer-package"]
    got = get_build(c, digest)
    assert got.status_code == 200 and got.content == TGZ
    assert got.headers["content-type"] == "application/gzip" and got.headers["x-kms-build-key"] == KEY
    # A new build replaces the old one.
    assert put_build(c, digest, key="build-2", body=b"\x1f\x8bnew").status_code == 204
    assert get_build(c, digest).content == b"\x1f\x8bnew"


@pytest.mark.parametrize(("token", "status"), [(None, 401), ("other-token", 403), ("unknown", 401)])
def test_only_the_deployer_puts_or_gets_a_build(token_dir, token, status):
    c = client(make(token_dir=token_dir))
    digest = uploaded(c)
    assert put_build(c, digest, bearer=token).status_code == status
    assert put_build(c, digest).status_code == 204
    assert get_build(c, digest, bearer=token).status_code == status


def test_a_build_needs_its_package_a_key_and_a_bounded_size(token_dir, monkeypatch):
    c = client(make(token_dir=token_dir))
    digest = uploaded(c)
    assert put_build(c, "sha256:" + "0" * 64).status_code == 404
    assert put_build(c, digest, key="").status_code == 422
    assert put_build(c, digest, body=b"").status_code == 422
    monkeypatch.setattr("app.kms.MAX_BUILD_BYTES", 10)
    assert put_build(c, digest).status_code == 413


def test_a_build_is_read_only_after_the_token_and_only_up_to_the_limit(token_dir, monkeypatch):
    service = make(token_dir=token_dir)
    digest = uploaded(client(service))
    sent = []

    async def endless():  # a chunked body without a length, that never ends
        while True:
            sent.append(1)
            yield b"x" * 1024

    with pytest.raises(Refused) as refused:
        asyncio.run(service.put_build(digest, "Bearer unknown", KEY, endless()))
    assert refused.value.http_status == 401 and sent == []  # refused before the body was read
    monkeypatch.setattr("app.kms.MAX_BUILD_BYTES", 10 * 1024)
    with pytest.raises(Refused) as refused:
        asyncio.run(service.put_build(digest, f"Bearer {DEPLOYER_TOKEN}", KEY, endless()))
    assert refused.value.http_status == 413 and len(sent) == 11  # read no further than the limit


def test_a_removed_package_takes_its_build_along(token_dir):
    c = client(make(token_dir=token_dir))
    digest = uploaded(c)
    put_build(c, digest)
    assert c.delete(f"/api/kms/packages/{digest}").status_code == 200
    assert get_build(c, digest).status_code == 404


def test_a_package_built_for_the_current_key_is_ready_to_deploy(token_dir):
    kube = watching()
    data = package()
    digest = digest_of(data)
    prepared(kube, **{digest: {"build": KEY}})
    c = client(make(kube=kube, token_dir=token_dir))
    # The ConfigMap names a build, but XANA holds none: not ready, the upload prepares it.
    uploaded(c, data)
    assert listed(c, digest)["preparation"]["status"] == "preparing"
    put_build(c, digest)
    kube.finish(verify_jobs(kube)[0]["metadata"]["name"], 0, verified_and_built())
    assert listed(c, digest)["preparation"] == {"status": "ready", "build": KEY, "message": None}
    # The same file again: ready, nothing started.
    uploaded(c, data)
    assert len(verify_jobs(kube)) == 1


def test_a_build_for_another_key_is_not_ready(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    put_build(c, digest, key="old-key")
    prepared(kube, **{digest: {"build": "old-key"}})
    assert listed(c, digest)["preparation"]["status"] == "not_prepared"


def test_a_failed_build_does_not_reject_the_package(token_dir):
    kube = watching()
    prepared(kube)
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    kube.finish(
        verify_jobs(kube)[0]["metadata"]["name"], 0, verified_and_built(prepare_message="helmfile template failed")
    )
    found = listed(c, digest)
    assert found["verification"]["status"] == "verified"
    assert found["preparation"] == {"status": "failed", "build": KEY, "message": "helmfile template failed"}
    # Not prepared is no reason to refuse: the deploy builds itself.
    assert (
        c.post("/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest}).status_code
        == 200
    )


def test_a_check_that_could_not_run_is_a_failed_preparation(token_dir):
    kube = watching()
    prepared(kube)
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    kube.finish(
        verify_jobs(kube)[0]["metadata"]["name"], 1, {"contract": 1, "outcome": "failed", "message": "no network"}
    )
    assert listed(c, digest)["preparation"] == {"status": "failed", "build": KEY, "message": "no network"}


def test_prepare_again_starts_the_verify_job_again(token_dir):
    kube = watching()
    prepared(kube)
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    kube.finish(verify_jobs(kube)[0]["metadata"]["name"], 0, verified_and_built(prepare_message="x"))
    again = c.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    assert again.status_code == 200 and again.json()["build"] == KEY
    assert len(verify_jobs(kube)) == 2
    assert listed(c, digest)["preparation"]["status"] == "preparing"


def test_without_a_build_key_nothing_is_ready_and_nothing_prepared_again(token_dir):
    kube = Kube()  # a deployer that publishes no build key yet
    service = make(kube=kube, token_dir=token_dir)
    c = client(service)
    digest = uploaded(c)
    assert listed(c, digest)["preparation"]["status"] in ("not_prepared", "failed")
    assert asyncio.run(service.prepare_next()) is None


# Preparing again when the deployer's build key changes: one package at a time, never beside another action


def built_for(kube, c, digest, key):
    put_build(c, digest, key=key)
    entry = {digest: {"build": key}}
    current = kube.configmaps.get("kms-deployer-prepared", {"data": {}})["data"]
    current.update(
        {
            d.removeprefix("sha256:"): json.dumps({"build": k["build"], "fingerprint": "e" * 64})
            for d, k in entry.items()
        }
    )
    kube.configmaps["kms-deployer-prepared"] = {"data": current}


def two_built_packages(token_dir, key="old-key"):
    kube = Kube()
    prepared(kube, build=key)
    service = make(kube=kube, token_dir=token_dir)
    c = client(service)
    first = uploaded(c, package(version="1.0.0"))
    second = uploaded(c, package(version="1.1.0"))
    for digest in (first, second):
        built_for(kube, c, digest, key)
    kube.auto_verify = False
    return kube, service, c, first, second


def test_a_new_build_key_prepares_the_packages_again_one_at_a_time(token_dir):
    kube, service, c, first, second = two_built_packages(token_dir)
    assert listed(c, first)["preparation"]["status"] == "ready"
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = KEY  # a new deployer image
    assert listed(c, first)["preparation"]["status"] == "not_prepared"
    before = len(verify_jobs(kube))
    job = asyncio.run(service.prepare_next())
    assert job["package"]["digest"] == second  # the newest first
    assert job["requested_by"] == "xana" and job["build"] == KEY
    assert len(verify_jobs(kube)) == before + 1
    assert asyncio.run(service.prepare_next()) is None  # one at a time
    # Being prepared again, the package stays verified and deployable (the deploy then builds itself).
    assert listed(c, second)["verification"]["status"] == "verified"
    assert listed(c, second)["preparation"]["status"] == "preparing"
    built_for(kube, c, second, KEY)
    kube.finish(job["job"], 0, verified_and_built())
    nxt = asyncio.run(service.prepare_next())
    assert nxt["package"]["digest"] == first
    built_for(kube, c, first, KEY)
    kube.finish(nxt["job"], 0, verified_and_built())
    assert asyncio.run(service.prepare_next()) is None  # all ready
    assert [listed(c, d)["preparation"]["status"] for d in (first, second)] == ["ready", "ready"]


def test_nothing_is_prepared_again_while_a_deploy_runs_or_a_lease_is_held(token_dir):
    kube, service, c, first, _ = two_built_packages(token_dir)
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = KEY
    deploy = c.post(
        "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": first, "dry_run": False}
    )
    assert deploy.status_code == 200
    assert asyncio.run(service.prepare_next()) is None
    kube.finish(deploy.json()["job"], 0, {"contract": 1, "outcome": "succeeded"})
    kube.leases["kms-deployer-model"] = {"spec": {"holderIdentity": "j/p", "renewTime": "2099-01-01T00:00:00.000000Z"}}
    assert asyncio.run(service.prepare_next()) is None
    kube.leases["kms-deployer-model"] = {"spec": {}}
    assert asyncio.run(service.prepare_next()) is not None


def test_a_failed_preparation_is_not_retried_until_the_key_changes(token_dir):
    kube, service, c, first, second = two_built_packages(token_dir)
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = KEY
    for _ in range(2):
        job = asyncio.run(service.prepare_next())
        kube.finish(job["job"], 0, verified_and_built(prepare_message="helmfile template failed"))
    assert asyncio.run(service.prepare_next()) is None
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = "newer-key"
    assert asyncio.run(service.prepare_next()) is not None


def test_a_rejected_package_is_not_prepared_again(token_dir):
    kube, service, c, first, second = two_built_packages(token_dir)
    for digest in (first, second):
        c.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
        check_ends(kube, 3, REJECTED)
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = KEY
    assert asyncio.run(service.prepare_next()) is None


def test_preparing_again_runs_in_the_background_and_stops(token_dir):
    kube, service, c, first, second = two_built_packages(token_dir)
    kube.configmaps["kms-deployer-prepared"]["data"]["build"] = KEY

    async def run():
        service.watch_builds(interval_s=0.01)
        for _ in range(100):
            if len(verify_jobs(kube)) > 2:
                break
            await asyncio.sleep(0.01)
        await service.stop_watching()

    before = len(verify_jobs(kube))
    asyncio.run(run())
    assert len(verify_jobs(kube)) == before + 1


def test_a_failing_round_does_not_stop_the_watch(token_dir, caplog):
    service = make(token_dir=token_dir)
    calls = []

    async def boom():
        calls.append(1)
        raise RuntimeError("kube down")

    service.prepare_next = boom

    async def run():
        service.watch_builds(interval_s=0.01)
        await asyncio.sleep(0.08)
        await service.stop_watching()

    with caplog.at_level(logging.WARNING):
        asyncio.run(run())
    assert len(calls) > 1
    assert "kms_prepare_round_failed" in caplog.text


# A deploy reports itself deployed early; the re-snapshot and catch-up go on in the same Job


def deploy_log(*phases, steps=9):
    lines = [
        "2026-12-08T18:00:01Z kms-deployer: lease started",
        "2026-12-08T18:00:01Z kms-deployer: lease completed",
        "2026-12-08T18:00:02Z kms-deployer: deploy started",
        "step 5/9 install the new package: done",
        "  took 20s (18:00:20Z to 18:00:40Z)",
    ]
    for i, phase in enumerate(phases):
        k = 6 + i
        lines.append(f"step {k}/{steps} the step {k}: started")
        progress = {"phase": phase, "validation": "running", "job": "f1e2", "step": k, "steps": steps}
        lines.append(f"2026-12-08T18:0{i + 1}:00Z kms-deployer progress: {json.dumps(progress)}")
    return "\n".join(lines) + "\n"


def a_deploy(c):
    digest = uploaded(c)
    return c.post(
        "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": False}
    ).json()["job"]


def test_a_deploy_is_deployed_while_it_catches_up_then_finishes(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    job = a_deploy(c)
    kube.run(job, deploy_log())
    running = c.get(f"/api/kms/actions/{job}").json()
    assert (running["phase"], running["deployed"]) == ("running", None)
    assert running["resync"] == {"step": 5, "steps": 9, "name": "install the new package", "status": "done"}
    log = deploy_log("catching-up", "snapshots-done") + "kms-deployer progress: not json\n"
    kube.run(job, log)
    found = c.get(f"/api/kms/actions/{job}").json()
    assert (found["state"], found["phase"], found["outcome"]) == ("running", "catching_up", None)
    assert found["deployed"]["phase"] == "catching-up" and found["deployed"]["step"] == 6
    assert found["progress"]["phase"] == "snapshots-done"
    assert found["resync"] == {"step": 7, "steps": 9, "name": "the step 7", "status": "started"}
    log += "step 9/9 end the degraded state: done\n"
    kube.finish(job, 0, {"contract": 1, "outcome": "succeeded", "step": ""}, log)
    done = c.get(f"/api/kms/actions/{job}").json()
    assert (done["state"], done["phase"], done["outcome"]) == ("finished", "finished", "succeeded")
    assert done["deployed"]["phase"] == "catching-up"
    # The record keeps the outcome, not the live reading.
    [record] = [a for a in c.get("/api/kms").json()["actions"] if a["job"] == job]
    assert "phase" not in record and "deployed" not in record


def test_a_catch_up_failure_after_deployed_stays_deployed(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    job = a_deploy(c)
    failed = {"contract": 1, "outcome": "failed", "step": "deploy", "message": "RESYNC FAILED in step 8/9"}
    kube.finish(job, 1, failed, deploy_log("catching-up"))
    done = c.get(f"/api/kms/actions/{job}").json()
    assert done["outcome"] == "failed" and done["deployed"]["phase"] == "catching-up"


def test_the_postgres_store_keeps_builds_and_the_build_key_of_an_action(fresh_database):
    from app.kms import PostgresKmsStore
    from app.memory.migrate import Migrator
    from app.memory.store import Database

    url = fresh_database()

    async def run():
        await Migrator(url).apply()
        db = Database(url)
        store = PostgresKmsStore(db)
        data = package()
        found = identify(data)
        assert await store.put_build(found["digest"], TGZ, KEY) is False  # no such package
        await store.add_package(found, data, "alex")
        assert await store.put_build(found["digest"], TGZ, "old") is True
        assert await store.put_build(found["digest"], TGZ + b"!", KEY) is True
        assert await store.build(found["digest"]) == (TGZ + b"!", KEY)
        assert await store.builds() == {found["digest"]: KEY}
        record = {
            "job": "kms-xana-package-verify-1",
            "target": "package",
            "action": "verify",
            "dry_run": False,
            "package": {k: found[k] for k in ("name", "version", "digest")},
            "requested_by": "xana",
            "requested_at": "2026-12-08T18:00:00+00:00",
            "build": KEY,
        }
        await store.add_action(record)
        assert (await store.action(record["job"]))["build"] == KEY
        await store.remove_package(found["digest"])
        assert await store.build(found["digest"]) is None and await store.builds() == {}
        await db.close()

    asyncio.run(run())


# The deployer's own examples (2026-12-08): its build key format and a real deploy log

REAL_KEY = "sha256:" + "1329e28d" * 8  # 71 characters: opaque to XANA


def test_the_deployers_build_key_and_results(token_dir):
    kube = watching()
    prepared(kube, build=REAL_KEY)
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    assert put_build(c, digest, key=REAL_KEY).status_code == 204
    prepared(kube, build=REAL_KEY, **{digest: {"build": REAL_KEY, "name": "example", "version": "1.0.0"}})
    result = {
        "contract": 1,
        "target": "package",
        "action": "verify",
        "dryRun": False,
        "outcome": "succeeded",
        "requestedBy": "alex",
        "step": "",
        "message": "",
        "prepared": True,
        "prepareMessage": None,
        "build": REAL_KEY,
        "truncated": False,
    }
    check_ends(kube, 0, result)
    found = listed(c, digest)
    assert found["verification"]["status"] == "verified"
    assert found["preparation"] == {"status": "ready", "build": REAL_KEY, "message": None}
    # A rejected package is not built: it shows as rejected, its preparation says why.
    c.post("/api/kms/actions", json={"target": "package", "action": "verify", "digest": digest})
    check_ends(
        kube,
        3,
        {**REJECTED, "prepared": False, "prepareMessage": "a rejected package is not prepared", "build": REAL_KEY},
    )
    assert listed(c, digest)["verification"]["status"] == "rejected"


def progress(at, phase, step):
    """A progress line exactly as the deployer writes it (compact JSON)."""
    body = {"phase": phase, "validation": "running", "job": "caf9f9e6", "step": step, "steps": 9}
    return f"2026-12-08T{at}Z kms-deployer progress: {json.dumps(body, separators=(',', ':'))}"


REAL_DEPLOY_LOG = f"""\
2026-12-08T16:36:00Z kms-deployer: lease started
2026-12-08T16:36:00Z kms-deployer: lease completed
2026-12-08T16:36:01Z kms-deployer: prepared started
2026-12-08T16:36:02Z kms-deployer: prepared completed
2026-12-08T16:36:02Z kms-deployer: deploy started
step 6/9 start the new package's validation job: started
  16:36:30Z the job runs with all its tasks
step 6/9 start the new package's validation job: done
  took 12s (16:36:28Z to 16:36:40Z)
{progress("16:36:40", "catching-up", 7)}
step 7/9 trigger a complete re-snapshot: started
{progress("16:38:10", "snapshots-done", 8)}
{progress("16:39:20", "consumers-quiet", 8)}
"""


def test_a_real_deploy_log(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    job = a_deploy(c)
    kube.run(job, REAL_DEPLOY_LOG)
    found = c.get(f"/api/kms/actions/{job}").json()
    assert found["phase"] == "catching_up"
    assert (found["deployed"]["phase"], found["deployed"]["step"]) == ("catching-up", 7)
    assert found["progress"]["phase"] == "consumers-quiet"
    assert found["resync"] == {"step": 7, "steps": 9, "name": "trigger a complete re-snapshot", "status": "started"}
    assert [s["step"] for s in found["steps"]] == ["lease", "prepared", "deploy"]


# The decision before the click: a ready package's fingerprint against the running validation's, without a Job


def ready_package(token_dir, fingerprint="e" * 64):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    put_build(c, digest)
    prepared(kube, **{digest: {"build": KEY, "fingerprint": fingerprint}})
    return kube, c, digest


def test_a_ready_package_replaces_a_validation_with_another_fingerprint(token_dir):
    kube, c, digest = ready_package(token_dir)  # the validation runs fingerprint f…
    found = listed(c, digest)
    assert (found["preparation"]["status"], found["decision"]) == ("ready", "replace")


def test_a_ready_package_with_the_running_fingerprint_is_unchanged(token_dir):
    kube, c, digest = ready_package(token_dir, fingerprint="f" * 64)
    assert listed(c, digest)["decision"] == "unchanged"


def test_without_a_running_validation_it_is_the_first_deploy(token_dir):
    kube, c, digest = ready_package(token_dir)
    del kube.configmaps["shacl-validation-fingerprint"]
    assert listed(c, digest)["decision"] == "first"
    kube.configmaps["shacl-validation-fingerprint"] = {"data": {"package.name": "example"}}
    assert listed(c, digest)["decision"] == "first"


@pytest.mark.parametrize("fingerprint", [None, "", "E" * 64, "e" * 63, "not hex" * 9])
def test_a_build_without_a_valid_fingerprint_is_not_ready(token_dir, fingerprint):
    kube, c, digest = ready_package(token_dir, fingerprint=fingerprint)
    found = listed(c, digest)
    assert (found["preparation"]["status"], found["decision"]) == ("not_prepared", None)


def test_no_decision_without_a_build_or_when_the_validation_cannot_be_read(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    assert listed(c, digest)["decision"] is None
    kube, c, digest = ready_package(token_dir)
    kube.configmaps["shacl-validation-fingerprint"]["data"]["fingerprint"] = "garbage"
    assert listed(c, digest)["decision"] == "first"


def test_the_watch_waits_one_interval_before_its_first_round(token_dir):
    service = make(token_dir=token_dir)
    rounds = []

    async def counted():
        rounds.append(1)

    service.prepare_next = counted

    async def run():
        service.watch_builds(interval_s=0.2)
        await asyncio.sleep(0.05)  # the database may not be migrated yet at startup
        early = len(rounds)
        await service.stop_watching()
        return early

    assert asyncio.run(run()) == 0


def test_two_reads_after_a_job_ended_record_its_outcome_once_and_reach_only_reads(token_dir):
    """The one GET with an effect (gh-36-operator-sessions, decision 4): reading the KMS area records the outcome of
    a Job that has already ended, the same whoever reads, and asks the platform nothing but reads."""
    kube = Kube()
    store = MemoryKmsStore()
    finished = []
    record = store.finish_action

    async def counted(job, outcome, exit_code, result):
        finished.append(job)
        await record(job, outcome, exit_code, result)

    store.finish_action = counted
    admin = client(make(kube=kube, token_dir=token_dir, store=store))
    reader = client(make(kube=kube, token_dir=token_dir, store=store, session=Session(roles=(), user="robin")))
    job = admin.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()["job"]
    kube.finish(job, 0, {"contract": 1, "outcome": "succeeded"})
    kube.requests.clear()
    first = {a["job"]: a for a in admin.get("/api/kms").json()["actions"]}[job]
    second = reader.get(f"/api/kms/actions/{job}").json()
    assert finished == [job]
    assert first["outcome"] == second["outcome"] == "succeeded"
    assert store.records[job]["requested_by"] == "alex"  # whoever read it later
    assert {r.method for r in kube.requests} <= {"GET"}


# The history of KMS actions


def history(c, **params) -> list[dict]:
    answer = c.get("/api/kms/history", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()["actions"]


def test_a_deploy_is_in_the_history_running_then_ok(token_dir, caplog):
    caplog.set_level(logging.INFO, logger="app.kms")
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    assert history(c) == []  # the upload's own check is XANA's, not an action of the history
    job = c.post(
        "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": False}
    ).json()["job"]
    [entry] = history(c)
    assert {k: entry[k] for k in ("operator", "action", "target", "dry_run", "job", "result", "reason")} == {
        "operator": "alex",
        "action": "deploy",
        "target": "validation",
        "dry_run": False,
        "job": job,
        "result": "running",
        "reason": None,
    }
    assert entry["package"] == {"name": "example", "version": "1.0.0", "digest": digest}
    assert entry["at"] and entry["finished_at"] is None
    kube.finish(job, 0, {"contract": 1, "outcome": "succeeded"})
    c.get(f"/api/kms/actions/{job}")
    [entry] = history(c)
    assert (entry["result"], entry["reason"]) == ("ok", None) and entry["finished_at"]
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("kms_history")]
    assert lines and all("token" not in line.lower() and "data_url" not in line for line in lines)


def test_a_deploy_that_fails_is_in_the_history_with_its_reason(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    job = c.post(
        "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": True}
    ).json()["job"]
    kube.finish(job, 1, {"outcome": "failed", "step": "deploy", "message": "make validation-deploy exited with 2"})
    # Nobody reads the progress: the state completes the action, and the history learns its result.
    c.get("/api/kms")
    [entry] = history(c)
    assert entry["dry_run"] is True
    assert (entry["result"], entry["reason"]) == ("failed", "failed: make validation-deploy exited with 2")


def test_a_refused_undeploy_is_in_the_history_with_the_operator_and_the_package_it_named(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    reader = client(make(kube=kube, token_dir=token_dir, store=store, session=Session(roles=(), user="kim")))
    assert reader.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).status_code == 403
    assert not kube.jobs
    [entry] = history(client(make(kube=kube, token_dir=token_dir, store=store)))
    assert (entry["operator"], entry["action"], entry["result"]) == ("kim", "undeploy", "refused")
    assert "kms-admin" in entry["reason"] and entry["job"] is None and entry["finished_at"] is None
    # An undeploy names the package the validation held.
    assert entry["package"] == {"name": "example", "version": "0.9.0", "digest": "sha256:" + "a" * 64}


def test_a_deploy_of_an_unknown_package_is_refused_in_the_history(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    unknown = "sha256:" + "0" * 64
    assert (
        c.post("/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": unknown}).status_code
        == 404
    )
    [entry] = history(c)
    assert entry["result"] == "refused" and entry["package"] == {"name": None, "version": None, "digest": unknown}
    assert entry["reason"] == f"No uploaded package has the digest {unknown}."


def test_an_undeploy_whose_job_cannot_start_is_failed_in_the_history(token_dir):
    kube = Kube()
    kube.refuse_jobs = True
    c = client(make(kube=kube, token_dir=token_dir))
    assert c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).status_code == 503
    [entry] = history(c)
    assert entry["result"] == "failed" and "kmsDeployer.callers" in entry["reason"]


def test_an_import_is_in_the_history_and_a_reason_is_one_short_line(token_dir, monkeypatch):
    monkeypatch.setattr(kms_module, "REASON_MAX", 40)
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    digest = uploaded(c)
    job = c.post(
        "/api/kms/actions", json={"target": "model", "action": "import", "digest": digest, "dry_run": False}
    ).json()["job"]
    kube.finish(job, 4, {"outcome": "busy", "message": "another deploy holds the Lease\nsince 18:00 and longer"})
    c.get(f"/api/kms/actions/{job}")
    [entry] = history(c)
    assert entry["action"] == "import" and entry["target"] == "model"
    assert entry["result"] == "failed" and len(entry["reason"]) == 40 and "\n" not in entry["reason"]
    assert entry["reason"].startswith("busy: another deploy holds the Lease")


def test_without_an_operator_the_history_names_xana(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir, session=Session(enabled=False)))
    c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"})
    [entry] = history(c)
    assert entry["operator"] == "xana"


def test_the_history_is_newest_first_and_bounded(token_dir):
    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir))
    jobs = [
        c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).json()["job"] for _ in range(3)
    ]
    assert [e["job"] for e in history(c)] == jobs[::-1]
    assert [e["job"] for e in history(c, limit=2)] == jobs[:0:-1]
    for limit in (0, 201, "many"):
        answer = c.get("/api/kms/history", params={"limit": limit})
        assert answer.status_code == 422 and answer.json()["error"]["kind"] == "invalid"


def test_the_history_when_kms_deployment_is_off(token_dir):
    c = client(make(token_dir=token_dir, enabled=False))
    assert c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).status_code == 409
    assert c.get("/api/kms/history").json() == {
        "enabled": False,
        "actions": [],
        "detail": "KMS deployment is off in this XANA.",
    }


def test_a_history_that_cannot_be_written_does_not_stop_the_action(token_dir, caplog):
    class Broken(MemoryKmsStore):
        async def add_history(self, entry, **limits):
            raise OSError("disk full")

    kube = Kube()
    c = client(make(kube=kube, token_dir=token_dir, store=Broken()))
    answer = c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"})
    assert answer.status_code == 200 and kube.jobs
    assert "could not be added to the history: OSError" in caplog.text


def signed_in_app(kube, store, token_dir):
    """The whole app with sign-in on, its KMS service on the given platform and store; `kim` has neither KMS role
    (Factory-Reader only), `fran` has Factory-Admin but not kms-admin, `alex` has both."""
    from app.main import create_app

    configured = make_settings(
        keycloak_url=URL,
        keycloak_client_id="scorpio",
        llm_provider="scripted",
        kms_deploy_enabled=True,
        kms_package_base_url=BASE,
        platform_namespace="iff",
        kms_prepare_interval_s=3600,
    )
    realm = Realm(alex=ADMIN, kim=READER, fran={"resource_access": {"scorpio": {"roles": ["Factory-Admin"]}}})
    app = create_app(configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm)))
    reader = KubeReader(
        configured, api_url=KUBE, token_dir=token_dir, transport=httpx.MockTransport(kube), verify=False
    )
    app.state.kms = KmsService(configured, store, app.state.session, reader)
    return app


def kept_history(store) -> list[dict]:
    return asyncio.run(store.history(50))


def test_with_sign_in_on_an_operator_with_neither_role_is_refused_and_nothing_is_stored(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    digest = uploaded(client(make(kube=kube, token_dir=token_dir, store=store)))
    assert kube.verifies and kept_history(store) == []
    with TestClient(signed_in_app(kube, store, token_dir), headers=HEADER) as c:
        assert api_sign_in(c, "kim").status_code == 302
        answer = c.post(
            "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": False}
        )
    assert answer.status_code == 403
    error = answer.json()["error"]
    assert error["kind"] == "unauthorized" and "kms-admin or Factory-Admin" in error["message"]
    assert not kube.jobs
    assert kept_history(store) == []
    # The same app does create the Job and its entry for an operator with kms-admin.
    with TestClient(signed_in_app(kube, store, token_dir), headers=HEADER) as c:
        assert api_sign_in(c, "alex").status_code == 302
        deploy = {"target": "validation", "action": "deploy", "digest": digest, "dry_run": False}
        assert c.post("/api/kms/actions", json=deploy).status_code == 200
    assert len(kube.jobs) == 1
    assert [(e["operator"], e["result"]) for e in kept_history(store)] == [("alex", "running")]


def test_with_sign_in_on_a_factory_admin_is_refused_a_deploy_and_the_refusal_is_in_the_history(token_dir):
    kube = Kube()
    store = MemoryKmsStore()
    digest = uploaded(client(make(kube=kube, token_dir=token_dir, store=store)))
    with TestClient(signed_in_app(kube, store, token_dir), headers=HEADER) as c:
        assert api_sign_in(c, "fran").status_code == 302
        answer = c.post(
            "/api/kms/actions", json={"target": "validation", "action": "deploy", "digest": digest, "dry_run": False}
        )
    assert answer.status_code == 403
    error = answer.json()["error"]
    assert error["kind"] == "unauthorized" and "kms-admin" in error["message"]
    assert not kube.jobs
    [entry] = kept_history(store)
    assert (entry["operator"], entry["action"], entry["target"], entry["result"]) == (
        "fran",
        "deploy",
        "validation",
        "refused",
    )
    assert entry["reason"] == error["message"] and entry["job"] is None
    assert entry["package"] == {"name": "example", "version": "1.0.0", "digest": digest}


def test_the_app_serves_the_history_route(block_network):
    from app.main import create_app

    app = create_app(make_settings())
    assert "/api/kms/history" in app.openapi()["paths"]


def test_the_postgres_store_keeps_the_history(fresh_database):
    from app.kms import PostgresKmsStore
    from app.memory.migrate import Migrator
    from app.memory.store import Database

    url = fresh_database()

    async def run():
        await Migrator(url).apply()
        db = Database(url)
        store = PostgresKmsStore(db)
        pkg = {"name": "example", "version": "1.0.0", "digest": "sha256:" + "1" * 64}
        base = {"operator": "alex", "action": "deploy", "target": "validation", "dry_run": False, "package": pkg}
        await store.add_history({**base, "job": "kms-xana-validation-deploy-1", "result": "running", "reason": None})
        await store.add_history(
            {**base, "operator": "kim", "action": "undeploy", "package": None, "job": None, "result": "refused",
             "reason": "Only an operator with the role kms-admin can deploy packages."}
        )  # fmt: skip
        await store.finish_history("kms-xana-validation-deploy-1", "failed", "busy: another deploy holds the Lease")
        await store.finish_history("kms-xana-validation-deploy-1", "ok", None)  # finished once only
        newest, oldest = await store.history(50)
        assert (newest["operator"], newest["result"], newest["package"]) == ("kim", "refused", None)
        assert (oldest["result"], oldest["reason"]) == ("failed", "busy: another deploy holds the Lease")
        assert oldest["package"] == pkg and oldest["finished_at"] and oldest["dry_run"] is False
        assert [e["operator"] for e in await store.history(1)] == ["kim"]
        await db.close()

    asyncio.run(run())


def _aged(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="microseconds")


HISTORY_ENTRY = {"operator": "alex", "action": "undeploy", "target": "validation", "dry_run": False, "package": None}


def test_the_memory_store_prunes_the_history_by_count_and_by_age():
    async def run():
        store = MemoryKmsStore()
        await store.add_history({**HISTORY_ENTRY, "job": "old", "result": "ok", "at": _aged(10)}, max_age_days=365)
        for n in range(4):
            await store.add_history({**HISTORY_ENTRY, "job": f"j{n}", "result": "running"}, max_entries=3)
        # By count: only the newest three stay, the oldest (the 10-day-old one, then j0) are gone.
        assert [e["job"] for e in await store.history(50)] == ["j3", "j2", "j1"]
        # By age: an entry older than max_age_days goes when the next one is added, whatever the count.
        store.entries[0]["at"] = _aged(8)
        await store.add_history({**HISTORY_ENTRY, "job": "j4", "result": "running"}, max_age_days=7)
        assert [e["job"] for e in await store.history(50)] == ["j4", "j3", "j2"]

    asyncio.run(run())


def test_the_history_keeps_1000_entries_and_365_days_by_default(monkeypatch):
    from app.kms import HISTORY_KEEP_DAYS, HISTORY_KEEP_ENTRIES

    s = make_settings()
    assert (s.kms_history_max_entries, s.kms_history_max_age_days) == (1000, 365)
    assert (HISTORY_KEEP_ENTRIES, HISTORY_KEEP_DAYS) == (1000, 365)
    monkeypatch.setenv("KMS_HISTORY_MAX_ENTRIES", "20")
    monkeypatch.setenv("KMS_HISTORY_MAX_AGE_DAYS", "30")
    s = make_settings()  # the environment's values, as the backend reads them
    assert (s.kms_history_max_entries, s.kms_history_max_age_days) == (20, 30)
    for wrong in ({"kms_history_max_entries": 0}, {"kms_history_max_age_days": 0}):
        with pytest.raises(ValueError):
            make_settings(**wrong)


def test_the_history_settings_bound_what_the_backend_keeps(token_dir):
    store = MemoryKmsStore()
    c = client(make(token_dir=token_dir, store=store, kms_history_max_entries=2, kms_history_max_age_days=1))
    for _ in range(3):
        assert c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).status_code == 200
    assert len(store.entries) == 2
    for entry in store.entries:
        entry["at"] = _aged(2)
    assert c.post("/api/kms/actions", json={"target": "validation", "action": "undeploy"}).status_code == 200
    assert len(history(c)) == 1


@pytest.mark.db
def test_the_postgres_store_prunes_the_history_by_count_and_by_age(fresh_database):
    import psycopg

    from app.kms import PostgresKmsStore
    from app.memory.migrate import Migrator
    from app.memory.store import Database

    url = fresh_database()

    async def run():
        await Migrator(url).apply()
        db = Database(url)
        store = PostgresKmsStore(db)
        for n in range(4):
            await store.add_history({**HISTORY_ENTRY, "job": f"j{n}", "result": "running"}, max_entries=3)
        assert [e["job"] for e in await store.history(50)] == ["j3", "j2", "j1"]
        with psycopg.connect(url) as conn:
            conn.execute("UPDATE kms_history SET at = now() - interval '8 days' WHERE job = 'j1'")
        await store.add_history({**HISTORY_ENTRY, "job": "j4", "result": "running"}, max_age_days=7)
        assert [e["job"] for e in await store.history(50)] == ["j4", "j3", "j2"]
        await db.close()
        with psycopg.connect(url) as conn:
            indexes = [r[0] for r in conn.execute("SELECT indexdef FROM pg_indexes WHERE tablename = 'kms_history'")]
        assert any("(at DESC, id DESC)" in i for i in indexes)

    asyncio.run(run())


@pytest.mark.db
def test_the_migration_makes_the_history_table_without_a_token(fresh_database):
    import psycopg

    from app.memory.migrate import Migrator

    url = fresh_database()
    asyncio.run(Migrator(url).apply())
    with psycopg.connect(url) as conn:
        columns = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'kms_history'"
                " ORDER BY ordinal_position"
            )
        ]
    assert columns == [
        "id", "at", "operator", "action", "target", "dry_run", "package_name", "package_version", "package_digest",
        "job", "result", "reason", "finished_at",
    ]  # fmt: skip
    assert not any("token" in c or "body" in c for c in columns)


# ── The upload checks the caller before it reads the body ───────────────────


def upload_counted(name: str, size: int, declared: bool, token_dir) -> tuple[int, str, int, MemoryKmsStore]:
    """`size` bytes posted to the upload as `name`, straight to the app: its status, body, the bytes it read, and
    the store, which should keep nothing."""
    store = MemoryKmsStore()
    app = signed_in_app(Kube(), store, token_dir)
    with TestClient(app, headers=HEADER) as c:
        assert api_sign_in(c, name).status_code == 302
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
        status, body, read = c.portal.call(send_counted, app, cookie, size, declared, "/api/kms/packages")
    return status, body, read, store


def test_a_caller_who_may_not_upload_makes_the_backend_read_nothing(token_dir):
    status, body, read, store = upload_counted("kim", 50 * 1024 * 1024, True, token_dir)
    assert status == 403 and "kms-admin or Factory-Admin" in body and read == 0
    assert asyncio.run(store.packages()) == []


def test_a_declared_length_above_the_package_limit_is_refused_unread(token_dir):
    status, body, read, store = upload_counted("alex", 60 * 1024 * 1024, True, token_dir)
    assert status == 413 and "a package may have at most 40 MB" in body and read == 0
    assert asyncio.run(store.packages()) == []


def test_an_upload_that_grows_past_the_limit_stops_being_read(token_dir):
    status, body, read, store = upload_counted("alex", 80 * 1024 * 1024, False, token_dir)
    assert status == 413 and "a package may have at most 40 MB" in body
    assert read <= MAX_UPLOAD_BODY_BYTES + 1024 * 1024
    assert asyncio.run(store.packages()) == []


def test_an_upload_that_is_no_json_object_with_name_and_data_url_is_refused(token_dir):
    with TestClient(signed_in_app(Kube(), MemoryKmsStore(), token_dir), headers=HEADER) as c:
        assert api_sign_in(c, "alex").status_code == 302
        answers = [c.post("/api/kms/packages", content=b"not json"), c.post("/api/kms/packages", json={"name": "x"})]
    for answer in answers:
        assert answer.status_code == 422
        assert answer.json()["error"]["message"] == "The upload needs a package name and a data URL."
