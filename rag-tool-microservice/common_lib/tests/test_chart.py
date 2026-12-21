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

"""The Helm chart: the database address it builds, and its probes.

Helm reads the database's Secret from the cluster, so a small stand-in for the
Kubernetes API serves it. Skipped without helm (3.13 or later).
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from common_lib.store.pgvector_store import _parse_dsn

CHART = Path(__file__).resolve().parents[3] / "helm" / "charts" / "rag-tool"
pytestmark = pytest.mark.skipif(not shutil.which("helm"), reason="helm is not installed")

SECRET = "/api/v1/namespaces/iff/secrets/db-user"


def _resource(name: str, kind: str) -> dict:
    return {"name": name, "kind": kind, "namespaced": True, "verbs": ["get", "list"]}


@pytest.fixture
def render(tmp_path):
    """Renders the chart with the database's user and password in a Secret."""
    answers = {
        "/version": {"major": "1", "minor": "31", "gitVersion": "v1.31.0"},
        "/api": {"kind": "APIVersions", "versions": ["v1"]},
        "/apis": {"kind": "APIGroupList", "apiVersion": "v1", "groups": []},
        "/api/v1": {
            "kind": "APIResourceList",
            "groupVersion": "v1",
            "resources": [_resource("secrets", "Secret")],
        },
    }

    class Api(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            answer = answers.get(self.path.partition("?")[0])
            body = json.dumps(
                answer or {"kind": "Status", "status": "Failure", "reason": "NotFound", "code": 404}
            ).encode()
            self.send_response(200 if answer else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    kubeconfig = tmp_path / "kubeconfig"
    kubeconfig.write_text(
        json.dumps(
            {
                "apiVersion": "v1",
                "kind": "Config",
                "current-context": "test",
                "clusters": [
                    {"name": "test", "cluster": {"server": f"http://127.0.0.1:{api.server_port}"}}
                ],
                "users": [{"name": "test", "user": {}}],
                "contexts": [{"name": "test", "context": {"cluster": "test", "user": "test"}}],
            }
        )
    )

    def run(template: str, user: str = "rag", password: str = "secret") -> str:
        answers[SECRET] = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "db-user", "namespace": "iff"},
            "data": {
                "username": base64.b64encode(user.encode()).decode(),
                "password": base64.b64encode(password.encode()).decode(),
            },
        }
        result = subprocess.run(
            ["helm", "template", "rag", str(CHART), "--dry-run=server", "--show-only",
             f"templates/{template}", "--kubeconfig", str(kubeconfig),
             "--set", "postgresCredential.secret=db-user"],
            capture_output=True, text=True, timeout=60,
        )  # fmt: skip
        assert result.returncode == 0, result.stderr
        return result.stdout

    yield run
    api.shutdown()
    api.server_close()


@pytest.mark.parametrize("service", ["ingestion", "retrieval"])
def test_any_user_and_password_reach_the_database_as_they_are(render, service):
    for text in ("plain", "a/b", "a#b", "a?b", "a%41b", "a+b", "a b", "a@b:c", "ä&=\"'\\"):
        rendered = render(f"{service}-secret.yaml", user=text, password=text)
        [dsn] = re.findall(r"^  PG_CONNECTION_STRING: (.+)$", rendered, re.MULTILINE)
        connection = _parse_dsn(json.loads(dsn))
        assert (connection["user"], connection["password"]) == (text, text)
        assert (connection["host"], connection["port"]) == ("acid-cluster.iff", 5432)
        assert connection["database"] == "rag"


def test_the_ingestion_pod_gets_requests_only_when_it_is_ready(render):
    rendered = render("ingestion-deployment.yaml")
    paths = dict(re.findall(r"(\w+)Probe:\n +httpGet:\n +path: (\S+)", rendered))
    assert paths == {"liveness": "/health", "readiness": "/ready"}


def _images(*settings: str) -> list[str]:
    result = subprocess.run(
        ["helm", "template", "rag", str(CHART), "--set", "postgresCredential.secret=", *settings],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    return sorted(re.findall(r'image: "?([^"\s]+)', result.stdout))


def test_the_published_images_of_the_charts_version_are_the_default():
    version = re.search(r'^appVersion: "?([^"\s]+)', (CHART / "Chart.yaml").read_text(), re.MULTILINE)[1]
    assert _images() == [
        f"ghcr.io/industryfusion/rag-tool-{name}:v{version}"
        for name in ("ingestion-service", "mcp", "retrieval-service")
    ]


def test_an_own_registry_and_tag_win():
    settings = [
        text
        for service in ("ingestion", "retrieval", "mcp")
        for text in ("--set", f"{service}.image.repository=reg.test/{service}", "--set-string", f"{service}.image.tag=2")
    ]
    assert _images(*settings) == ["reg.test/ingestion:2", "reg.test/mcp:2", "reg.test/retrieval:2"]
