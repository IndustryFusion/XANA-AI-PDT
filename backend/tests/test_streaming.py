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
"""The stream-processing routes: Flink, the Kubernetes API and Kafka, each faked at its boundary."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import errors, streaming
from app.streaming import KafkaReading, KubeReader, StreamingService, health_of
from tests.conftest import make_settings

FLINK = "http://flink.test:8081"
KUBE = "https://kube.test"
CORE = "aaaa0000000000000000000000000001"
SHACL = "bbbb0000000000000000000000000002"
OLD_CORE = "cccc0000000000000000000000000003"


def job(jid, name, state, start=1_000, duration=60_000):
    return {
        "jid": jid,
        "name": name,
        "state": state,
        "start-time": start,
        "duration": duration,
        "tasks": {"total": 10, "running": 10 if state == "RUNNING" else 0},
    }


class Flink:
    """A Flink session cluster's REST API with Core Services and the SHACL validation running."""

    def __init__(self):
        self.jobs = [
            job(CORE, "Core Services", "RUNNING", start=2_000),
            job(SHACL, "iff/shacl-validation", "RUNNING", start=3_000),
            job(OLD_CORE, "Core Services", "CANCELED", start=1_000),
        ] + [job(f"dead{i:028d}", "iff/shacl-validation", "CANCELED", start=500 + i) for i in range(30)]
        self.taskmanagers = [
            {
                "id": "tm-1",
                "slotsNumber": 3,
                "freeSlots": 1,
                "hardware": {"cpuCores": 1, "physicalMemory": 2_621_440_000},
                "memoryConfiguration": {
                    "totalProcessMemory": 2_621_440_000,
                    "totalFlinkMemory": 1_723_858_944,
                    "taskHeap": 593_494_005,
                    "managedMemory": 689_543_587,
                    "networkMemory": 172_385_896,
                },
            }
        ]
        self.vertices = {
            CORE: [
                {"id": "v-src", "name": "Source: Kafka Source -> Filter", "parallelism": 1},
                {"id": "v-agg", "name": "GroupWindowAggregate", "parallelism": 1},
            ],
            SHACL: [{"id": "s-src", "name": "Source: attributes_source[1]", "parallelism": 1}],
        }
        self.backpressure = {"v-src": ("ok", 0.0, 0.1), "v-agg": ("high", 0.9, 0.95), "s-src": ("ok", 0.0, 0.0)}
        self.metrics = {
            "v-src": {"Source__Kafka_Source.KafkaSourceReader.topic.iff_alerts_bulk.partition.0.currentOffset": 39},
            "s-src": {
                "Source__attributes_source[1].KafkaSourceReader.topic.iff_ngsild_attributes.partition.0"
                ".currentOffset": 989,
                "Source__attributes_source[1].pendingRecords": 10,
            },
        }
        # The exception history of the validation job: two failures, each of which restarted it.
        self.exceptions = {
            SHACL: {
                "exceptionHistory": {
                    "entries": [
                        {
                            "exceptionName": "java.lang.IllegalStateException",
                            "stacktrace": "java.lang.IllegalStateException: Constraint record without an entity id\n"
                            "\tat org.example.Validate.check(Validate.java:42)\n",
                            "timestamp": 1_766_400_000_000,
                            "taskName": "Join -> Calc -> Sink: alerts (1/1)",
                            "endpoint": "10.42.0.17:6122",
                            "taskManagerId": "flink-deployment-taskmanager-1-2",
                            "failureLabels": {},
                            "concurrentExceptions": [{}],
                        },
                        {
                            "exceptionName": "java.util.concurrent.TimeoutException",
                            "stacktrace": "java.util.concurrent.TimeoutException\n"
                            "\tat org.example.Sink.flush(Sink.java:7)",
                            "timestamp": 1_766_300_000_000,
                            "taskName": "Source: attributes_source[1]",
                            "endpoint": "10.42.0.18:6122",
                            "taskManagerId": "flink-deployment-taskmanager-1-1",
                            "concurrentExceptions": [],
                        },
                    ],
                    "truncated": False,
                }
            }
        }
        self.restarts = {SHACL: "2", CORE: "0"}
        self.down = False
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if path == "/overview":
            return httpx.Response(
                200,
                json={
                    "taskmanagers": len(self.taskmanagers),
                    "slots-total": sum(t["slotsNumber"] for t in self.taskmanagers),
                    "slots-available": sum(t["freeSlots"] for t in self.taskmanagers),
                    "flink-version": "1.20.4",
                },
            )
        if path == "/taskmanagers":
            return httpx.Response(200, json={"taskmanagers": self.taskmanagers})
        if path == "/jobs/overview":
            return httpx.Response(200, json={"jobs": self.jobs})
        parts = path.strip("/").split("/")
        if parts[0] == "jobs" and len(parts) >= 2:
            known = {j["jid"]: j for j in self.jobs}
            if parts[1] not in known:
                return httpx.Response(404, json={"errors": ["Job could not be found."]})
            vertices = self.vertices.get(parts[1], [])
            if len(parts) == 2:
                return httpx.Response(200, json={**known[parts[1]], "vertices": vertices})
            if parts[2:] == ["exceptions"]:
                found = self.exceptions.get(parts[1], {"exceptionHistory": {"entries": [], "truncated": False}})
                most = int(request.url.params.get("maxExceptions", "100"))
                history = found.get("exceptionHistory")
                if history is not None:
                    entries = history["entries"]
                    found = {"exceptionHistory": {"entries": entries[:most], "truncated": len(entries) > most}}
                return httpx.Response(200, json=found)
            if parts[2:] == ["metrics"]:
                if request.url.params.get("get") != "numRestarts":
                    return httpx.Response(400, json={"errors": ["Unknown metric."]})
                value = self.restarts.get(parts[1])
                return httpx.Response(200, json=[] if value is None else [{"id": "numRestarts", "value": value}])
            vid = parts[3]
            if parts[4:] == ["backpressure"]:
                if vid not in self.backpressure:
                    return httpx.Response(200, json={"status": "deprecated"})
                level, ratio, busy = self.backpressure[vid]
                return httpx.Response(
                    200,
                    json={
                        "status": "ok",
                        "backpressureLevel": level,
                        "subtasks": [{"subtask": 0, "backpressureLevel": level, "ratio": ratio, "busyRatio": busy}],
                    },
                )
            if parts[4:] == ["subtasks", "metrics"]:
                values = self.metrics.get(vid, {})
                asked = request.url.params.get("get")
                if not asked:
                    return httpx.Response(200, json=[{"id": k} for k in values])
                return httpx.Response(200, json=[{"id": k, "max": values[k]} for k in asked.split(",") if k in values])
        return httpx.Response(404, json={"errors": ["Not found."]})


class Kube:
    """The Kubernetes API of namespace iff, as the backend's service account sees it."""

    def __init__(self):
        self.statement_sets = [
            {"metadata": {"name": "shacl-validation"}, "status": {"state": "RUNNING", "job_id": SHACL}}
        ]
        self.topics = [
            {"metadata": {"name": "iff.alerts"}, "spec": {"partitions": 1}},
            {"metadata": {"name": "iff.alerts.bulk"}, "spec": {}},
            {"metadata": {"name": "attributes"}, "spec": {"topicName": "iff.ngsild.attributes"}},
            {"metadata": {"name": "iff.idle"}, "spec": {}},
        ]
        self.deployments = [
            {
                "metadata": {"name": "flink-deployment"},
                "status": {"lifecycleState": "STABLE", "jobManagerDeploymentStatus": "READY"},
            }
        ]
        self.pods = [
            {
                "metadata": {
                    "name": "flink-deployment-taskmanager-1-2",
                    "labels": {"app": "flink-deployment", "component": "taskmanager"},
                },
                "status": {"phase": "Running", "containerStatuses": [{"ready": True, "restartCount": 2}]},
            }
        ]
        self.refuse: set[str] = set()
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        resource = request.url.path.rstrip("/").split("/")[-1]
        if resource in self.refuse:
            return httpx.Response(403, json={"kind": "Status", "reason": "Forbidden"})
        items = {
            "beamsqlstatementsets": self.statement_sets,
            "kafkatopics": self.topics,
            "flinkdeployments": self.deployments,
            "pods": self.pods,
        }.get(resource)
        if items is None:
            return httpx.Response(404, json={"kind": "Status"})
        return httpx.Response(200, json={"items": items})


class Kafka:
    def __init__(self):
        self.end = {
            "iff.alerts": {0: 56_683},
            "iff.alerts.bulk": {0: 40},
            "iff.ngsild.attributes": {0: 1_000},
            "iff.idle": {0: 0, 1: 0},
        }
        self.groups = {
            "alertakafkabridge": {"iff.alerts": {0: 56_583}},
            "timescaledbkafkabridge": {"iff.ngsild.attributes": {0: 1_200}},
        }
        self.down = False
        self.reads = 0

    async def read(self, topics):
        self.reads += 1
        if self.down:
            raise OSError("no broker")
        return KafkaReading(
            end={t: p for t, p in self.end.items() if t in topics},
            groups={g: {t: p for t, p in o.items() if t in topics} for g, o in self.groups.items()},
        )


@pytest.fixture
def token_dir(tmp_path):
    (tmp_path / "token").write_text("sa-token")
    (tmp_path / "ca.crt").write_text("")
    return tmp_path


def make_service(flink=None, kube=None, kafka=None, token_dir=None, clock=None, **settings):
    configured = make_settings(
        flink_rest_url=FLINK, kafka_bootstrap_servers="kafka.test:9092", platform_namespace="iff", **settings
    )
    kube_reader = KubeReader(
        configured, api_url=KUBE, token_dir=token_dir, transport=httpx.MockTransport(kube or Kube()), verify=False
    )
    return StreamingService(
        configured,
        kube=kube_reader,
        kafka=kafka or Kafka(),
        flink_transport=httpx.MockTransport(flink or Flink()),
        **({"clock": clock} if clock else {}),
    )


def client(service) -> TestClient:
    app = FastAPI()
    app.state.streaming = service
    errors.install(app)
    app.include_router(streaming.router)
    return TestClient(app)


# The health rule


@pytest.mark.parametrize(
    ("core", "validation", "status", "reason"),
    [
        ("RUNNING", "RUNNING", "healthy", None),
        ("RUNNING", None, "degraded", "SHACL validation is not running."),
        ("RUNNING", "FAILING", "degraded", "SHACL validation is not running."),
        ("CANCELED", "RUNNING", "unhealthy", "Core Services is not running."),
        (None, None, "unhealthy", "Core Services is not running."),
    ],
)
def test_health_rule(core, validation, status, reason):
    health = health_of(core, validation)
    assert health["status"] == status
    assert health["reason"] == reason


# Overview


def test_overview_cluster_and_jobs(token_dir):
    answer = client(make_service(token_dir=token_dir)).get("/api/streaming/flink").json()
    assert answer["version"] == "1.20.4"
    cluster = answer["cluster"]
    assert (cluster["taskmanagers"], cluster["slots_total"], cluster["slots_free"]) == (1, 3, 1)
    tm = cluster["taskmanager_list"][0]
    assert tm["id"] == "tm-1" and tm["slots"] == 3 and tm["free_slots"] == 1
    assert tm["memory"]["process_bytes"] == 2_621_440_000
    assert cluster["deployments"] == [{"name": "flink-deployment", "lifecycle": "STABLE", "job_manager": "READY"}]
    assert cluster["pods"] == [
        {
            "name": "flink-deployment-taskmanager-1-2",
            "component": "taskmanager",
            "phase": "Running",
            "ready": True,
            "restarts": 2,
        }
    ]
    assert answer["health"] == {"status": "healthy", "reason": None, "core": "RUNNING", "validation": "RUNNING"}
    # Running ones only: the 31 cancelled jobs of earlier deploys are counted.
    assert [(j["name"], j["state"], j["role"]) for j in answer["jobs"]] == [
        ("iff/shacl-validation", "RUNNING", "validation"),
        ("Core Services", "RUNNING", "core"),
    ]
    assert answer["finished_jobs"] == 31
    # The statement sets only find the validation job; the answer doesn't list them.
    assert "statement_sets" not in answer
    assert answer["problems"] == []
    assert answer["checked_at"]


def test_no_taskmanager_is_zero_taskmanagers_and_slots(token_dir):
    flink = Flink()
    flink.taskmanagers = []
    cluster = client(make_service(flink=flink, token_dir=token_dir)).get("/api/streaming/flink").json()["cluster"]
    assert (cluster["taskmanagers"], cluster["slots_total"], cluster["slots_free"]) == (0, 0, 0)
    assert cluster["taskmanager_list"] == []


def test_a_stopped_core_services_stays_visible(token_dir):
    flink = Flink()
    flink.jobs = [j for j in flink.jobs if j["jid"] != CORE]
    answer = client(make_service(flink=flink, token_dir=token_dir)).get("/api/streaming/flink").json()
    core = [j for j in answer["jobs"] if j["name"] == "Core Services"]
    assert [(j["id"], j["state"]) for j in core] == [(OLD_CORE, "CANCELED")]
    assert answer["health"]["status"] == "unhealthy"
    assert answer["finished_jobs"] == 30


def test_validation_found_by_name_without_statement_set_status(token_dir):
    kube = Kube()
    kube.statement_sets = [{"metadata": {"name": "shacl-validation"}, "status": {}}]
    answer = client(make_service(kube=kube, token_dir=token_dir)).get("/api/streaming/flink").json()
    assert answer["health"]["status"] == "healthy"


def test_validation_not_running_is_degraded(token_dir):
    flink = Flink()
    flink.jobs = [j for j in flink.jobs if j["jid"] != SHACL]
    kube = Kube()
    kube.statement_sets[0]["status"] = {"state": "DEPLOYING", "job_id": None}
    answer = client(make_service(flink=flink, kube=kube, token_dir=token_dir)).get("/api/streaming/flink").json()
    assert answer["health"] == {
        "status": "degraded",
        "reason": "SHACL validation is not running.",
        "core": "RUNNING",
        "validation": "CANCELED",
    }


def test_flink_down_is_unavailable_with_the_address(token_dir):
    flink = Flink()
    flink.down = True
    response = client(make_service(flink=flink, token_dir=token_dir)).get("/api/streaming/flink")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["kind"] == "unavailable"
    assert "Flink" in error["message"]
    assert error["details"]["probe"] == FLINK


def test_flink_back_answers_again_once_the_cached_answer_expired(token_dir):
    now = [100.0]
    flink = Flink()
    flink.down = True
    c = client(make_service(flink=flink, token_dir=token_dir, clock=lambda: now[0], health_cache_s=10))
    assert c.get("/api/streaming/flink").status_code == 503
    flink.down = False
    now[0] += 11
    response = c.get("/api/streaming/flink")
    assert response.status_code == 200
    assert response.json()["health"]["status"] == "healthy"


def test_kafka_back_answers_again_once_the_cached_answer_expired(token_dir):
    now = [100.0]
    kafka = Kafka()
    kafka.down = True
    c = client(make_service(kafka=kafka, token_dir=token_dir, clock=lambda: now[0], health_cache_s=10))
    assert c.get("/api/streaming/kafka/lag").status_code == 503
    kafka.down = False
    now[0] += 11
    assert c.get("/api/streaming/kafka/lag").status_code == 200


def test_flink_not_configured(token_dir):
    service = make_service(token_dir=token_dir)
    service._s = make_settings(flink_rest_url=None)
    response = client(service).get("/api/streaming/flink")
    assert response.status_code == 503
    assert "not configured" in response.json()["error"]["message"]


def test_outside_a_cluster_still_answers_from_flink(tmp_path):
    answer = client(make_service(token_dir=tmp_path / "none")).get("/api/streaming/flink").json()
    assert answer["health"]["status"] == "healthy"
    assert answer["cluster"]["pods"] is None
    assert any("outside a cluster" in p for p in answer["problems"])


def test_refused_statement_sets_name_the_permission(token_dir):
    kube = Kube()
    kube.refuse = {"beamsqlstatementsets", "pods", "flinkdeployments"}
    answer = client(make_service(kube=kube, token_dir=token_dir)).get("/api/streaming/flink").json()
    assert any("list beamsqlstatementsets" in p for p in answer["problems"])
    # Found by its job name instead.
    assert answer["health"]["status"] == "healthy"


def test_kube_requests_carry_the_token_and_stay_in_the_namespace(token_dir):
    kube = Kube()
    client(make_service(kube=kube, token_dir=token_dir)).get("/api/streaming/flink")
    assert kube.requests
    for request in kube.requests:
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer sa-token"
        assert request.url.path.startswith(("/api/v1/", "/apis/"))
        assert "/namespaces/iff/" in request.url.path


# Backpressure


def test_backpressure_worst_vertex_first(token_dir):
    answer = client(make_service(token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{CORE}/backpressure").json()
    assert answer["level"] == "high"
    assert [(v["name"], v["level"]) for v in answer["vertices"]] == [
        ("GroupWindowAggregate", "high"),
        ("Source: Kafka Source -> Filter", "ok"),
    ]
    assert answer["vertices"][0]["ratio"] == 0.9 and answer["vertices"][0]["busy_ratio"] == 0.95


def test_backpressure_without_sample_is_unknown(token_dir):
    flink = Flink()
    del flink.backpressure["v-agg"]
    answer = (
        client(make_service(flink=flink, token_dir=token_dir))
        .get(f"/api/streaming/flink/jobs/{CORE}/backpressure")
        .json()
    )
    assert answer["level"] == "ok"
    assert {v["name"]: v["level"] for v in answer["vertices"]}["GroupWindowAggregate"] == "unknown"


def test_backpressure_of_an_unknown_job(token_dir):
    response = client(make_service(token_dir=token_dir)).get("/api/streaming/flink/jobs/feedbeef/backpressure")
    assert response.status_code == 404
    assert response.json()["error"]["kind"] == "not_found"


def test_backpressure_rejects_a_job_id_that_is_a_path(token_dir):
    response = client(make_service(token_dir=token_dir)).get("/api/streaming/flink/jobs/..%2Foverview/backpressure")
    assert response.status_code in (404, 422)


# A job's exceptions and restarts


def test_exceptions_reach_the_reader_with_their_secrets_redacted(token_dir):
    flink = Flink()
    trace = (
        'org.apache.kafka.common.KafkaException: sasl.jaas.config=PlainLoginModule required password="p1";\n'
        "\tat org.example.Connect.open(Connect.java:7) url=jdbc:postgresql://admin:p2@db/x\n"
    )
    flink.exceptions[SHACL] = {
        "exceptionHistory": {
            "entries": [{"exceptionName": "token=p3", "stacktrace": trace, "timestamp": 1766400000000}],
            "truncated": False,
        }
    }
    answer = client(make_service(flink=flink, token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    [shown] = answer.json()["exceptions"]
    assert all(secret not in str(shown) for secret in ('"p1"', "p2", "p3"))
    assert shown["name"] == "token=***" and shown["message"] == "sasl.jaas.config=***"
    assert "Connect.java:7" in shown["stacktrace"] and "admin:***@db" in shown["stacktrace"]


def test_exceptions_of_a_job_newest_first_with_its_restarts(token_dir):
    flink = Flink()
    answer = client(make_service(flink=flink, token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    assert answer.status_code == 200
    body = answer.json()
    assert (body["job_id"], body["name"], body["state"], body["restarts"]) == (
        SHACL,
        "iff/shacl-validation",
        "RUNNING",
        2,
    )
    assert body["truncated"] is False and body["problems"] == [] and body["checked_at"]
    first, second = body["exceptions"]
    assert first == {
        "at": "2025-12-22T10:40:00Z",
        "name": "java.lang.IllegalStateException",
        "message": "Constraint record without an entity id",
        "stacktrace": "java.lang.IllegalStateException: Constraint record without an entity id\n"
        "\tat org.example.Validate.check(Validate.java:42)\n",
        "task": "Join -> Calc -> Sink: alerts (1/1)",
        "location": "10.42.0.17:6122",
        "taskmanager": "flink-deployment-taskmanager-1-2",
        "concurrent": 1,
    }
    assert (second["name"], second["message"], second["concurrent"]) == (
        "java.util.concurrent.TimeoutException",
        None,
        0,
    )
    [asked] = [r for r in flink.requests if r.url.path.endswith("/exceptions")]
    assert asked.url.params["maxExceptions"] == "10"


def test_exceptions_are_bounded_by_the_limit(token_dir, monkeypatch):
    from app import streaming as module

    monkeypatch.setattr(module, "TRACE_MAX", 30)
    c = client(make_service(token_dir=token_dir))
    body = c.get(f"/api/streaming/flink/jobs/{SHACL}/exceptions", params={"limit": 1}).json()
    assert len(body["exceptions"]) == 1 and body["truncated"] is True
    assert len(body["exceptions"][0]["stacktrace"]) == 30 and body["exceptions"][0]["stacktrace"].endswith("…")
    for limit in (0, 51, "all"):
        answer = c.get(f"/api/streaming/flink/jobs/{SHACL}/exceptions", params={"limit": limit})
        assert answer.status_code == 422 and answer.json()["error"]["kind"] == "invalid"


def test_a_job_without_exceptions(token_dir):
    body = client(make_service(token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{CORE}/exceptions").json()
    assert (body["exceptions"], body["restarts"], body["truncated"]) == ([], 0, False)


def test_a_restart_count_flink_does_not_give_is_a_problem_not_an_error(token_dir):
    flink = Flink()
    del flink.restarts[SHACL]
    body = client(make_service(flink=flink, token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    assert body.status_code == 200
    assert body.json()["restarts"] is None and len(body.json()["exceptions"]) == 2
    assert body.json()["problems"] == ["Flink reports no restart count (numRestarts) for this job."]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (lambda request: httpx.Response(404, json={"errors": ["Not found."]}), "Refused"),
        (lambda request: httpx.Response(500, json={"errors": ["Internal server error."]}), "HTTPStatusError"),
        (lambda request: httpx.Response(200, content=b"not json"), "JSONDecodeError"),
        (lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request)), "ReadTimeout"),
    ],
    ids=["404", "500", "not-json", "timeout"],
)
def test_a_restart_count_whose_metric_cannot_be_read_is_a_problem_not_an_error(token_dir, answer, error):
    flink = Flink()

    def metric_fails(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/jobs/{SHACL}/metrics":
            flink.requests.append(request)
            return answer(request)
        return flink(request)

    response = client(make_service(flink=metric_fails, token_dir=token_dir)).get(
        f"/api/streaming/flink/jobs/{SHACL}/exceptions"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["restarts"] is None and len(body["exceptions"]) == 2 and body["truncated"] is False
    assert body["problems"] == [f"Flink's restart count of this job can't be read ({error})."]
    assert any(r.url.path == f"/jobs/{SHACL}/metrics" for r in flink.requests)


def test_the_root_exception_of_a_flink_without_an_exception_history(token_dir):
    flink = Flink()
    flink.exceptions[SHACL] = {
        "root-exception": "org.apache.flink.runtime.JobException: Recovery is suppressed\n\tat x",
        "timestamp": 1_766_400_000_000,
        "all-exceptions": [],
        "truncated": False,
    }
    body = client(make_service(flink=flink, token_dir=token_dir)).get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    [entry] = body.json()["exceptions"]
    assert (entry["name"], entry["message"]) == ("org.apache.flink.runtime.JobException", "Recovery is suppressed")


def test_exceptions_of_an_unknown_job_are_not_found(token_dir):
    response = client(make_service(token_dir=token_dir)).get("/api/streaming/flink/jobs/" + "d" * 32 + "/exceptions")
    assert response.status_code == 404 and response.json()["error"]["kind"] == "not_found"


@pytest.mark.parametrize("job_id", ["feedbeef", "..%2Foverview", "A" * 32, "g" * 32])
def test_exceptions_refuse_a_job_id_that_is_not_one_without_asking_flink(token_dir, job_id):
    flink = Flink()
    response = client(make_service(flink=flink, token_dir=token_dir)).get(
        f"/api/streaming/flink/jobs/{job_id}/exceptions"
    )
    assert response.status_code in (404, 422)
    assert not flink.requests


def test_exceptions_when_flink_is_down_say_what_was_tried(token_dir):
    flink = Flink()
    flink.down = True
    response = client(make_service(flink=flink, token_dir=token_dir)).get(
        f"/api/streaming/flink/jobs/{SHACL}/exceptions"
    )
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["kind"] == "unavailable" and error["details"]["probe"] == FLINK


def test_exceptions_are_cached_briefly_unless_fresh(token_dir):
    flink = Flink()
    now = [0.0]
    c = client(make_service(flink=flink, token_dir=token_dir, clock=lambda: now[0], health_cache_s=10))
    c.get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    seen = len(flink.requests)
    c.get(f"/api/streaming/flink/jobs/{SHACL}/exceptions")
    assert len(flink.requests) == seen
    c.get(f"/api/streaming/flink/jobs/{SHACL}/exceptions", params={"fresh": "true"})
    assert len(flink.requests) > seen


# Kafka lag


def lag_by_topic(answer):
    return {t["topic"]: t for t in answer["topics"]}


def test_lag_per_topic_for_groups_and_flink_jobs(token_dir):
    answer = client(make_service(token_dir=token_dir)).get("/api/streaming/kafka/lag").json()
    topics = lag_by_topic(answer)
    assert list(topics) == ["iff.alerts", "iff.alerts.bulk", "iff.idle", "iff.ngsild.attributes"]
    alerts = topics["iff.alerts"]
    assert alerts["partitions"] == 1 and alerts["end_offset"] == 56_683
    assert alerts["consumers"] == [{"kind": "group", "name": "alertakafkabridge", "lag": 100, "behind": False}]
    bulk = topics["iff.alerts.bulk"]
    assert bulk["consumers"] == [{"kind": "flink", "name": "Core Services", "lag": 0, "behind": False}]
    attributes = topics["iff.ngsild.attributes"]
    # Lag first; a committed offset past the end read counts as no lag.
    assert attributes["consumers"] == [
        {"kind": "flink", "name": "iff/shacl-validation", "lag": 10, "behind": False},
        {"kind": "group", "name": "timescaledbkafkabridge", "lag": 0, "behind": False},
    ]
    assert topics["iff.idle"]["consumers"] == []
    assert topics["iff.idle"]["partitions"] == 2
    assert answer["problems"] == []
    assert answer["health"] == {"status": "healthy", "behind": []}
    assert answer["grace"] == {"min_records": 100, "samples": 3, "staleness_s": 30.0}


def test_lag_without_flink_still_answers_from_kafka(token_dir):
    flink = Flink()
    flink.down = True
    answer = client(make_service(flink=flink, token_dir=token_dir)).get("/api/streaming/kafka/lag").json()
    topics = lag_by_topic(answer)
    assert topics["iff.alerts"]["consumers"][0]["name"] == "alertakafkabridge"
    assert topics["iff.alerts.bulk"]["consumers"] == []
    assert any("Flink" in p for p in answer["problems"])


def test_kafka_down_is_unavailable(token_dir):
    kafka = Kafka()
    kafka.down = True
    response = client(make_service(kafka=kafka, token_dir=token_dir)).get("/api/streaming/kafka/lag")
    assert response.status_code == 503
    error = response.json()["error"]
    assert "Kafka" in error["message"]
    assert error["details"]["probe"] == "kafka.test:9092"


def test_lag_topics_refused_name_the_permission(token_dir):
    kube = Kube()
    kube.refuse = {"kafkatopics"}
    response = client(make_service(kube=kube, token_dir=token_dir)).get("/api/streaming/kafka/lag")
    assert response.status_code == 503
    assert "list kafkatopics" in response.json()["error"]["message"]


def test_lag_outside_a_cluster(tmp_path):
    response = client(make_service(token_dir=tmp_path / "none")).get("/api/streaming/kafka/lag")
    assert response.status_code == 503
    assert "outside a cluster" in response.json()["error"]["message"]


def test_kafka_not_configured(token_dir):
    service = make_service(token_dir=token_dir)
    service._s = make_settings(flink_rest_url=FLINK, kafka_bootstrap_servers=None)
    response = client(service).get("/api/streaming/kafka/lag")
    assert response.status_code == 503
    assert "not configured" in response.json()["error"]["message"]


def test_ambiguous_flink_topic_matches_both(token_dir):
    kube = Kube()
    kube.topics.append({"metadata": {"name": "iff_alerts.bulk"}, "spec": {}})
    kafka = Kafka()
    kafka.end["iff_alerts.bulk"] = {0: 40}
    answer = client(make_service(kube=kube, kafka=kafka, token_dir=token_dir)).get("/api/streaming/kafka/lag").json()
    topics = lag_by_topic(answer)
    assert topics["iff_alerts.bulk"]["consumers"] == [
        {"kind": "flink", "name": "Core Services", "lag": 0, "behind": False, "ambiguous": True}
    ]


# The grace rule: "behind" only for a lag that has lasted


def sampled(service, now, seconds, step=15, grow=None):
    """Reads the lag every `step` seconds for `seconds`, calling `grow()` before each read."""
    c = client(service)
    answer = None
    for _ in range(int(seconds // step)):
        if grow:
            grow()
        answer = c.get("/api/streaming/kafka/lag", params={"fresh": "true"}).json()
        now[0] += step
    return answer


def test_a_reader_that_keeps_up_with_a_stale_metric_is_not_behind(token_dir):
    # iff.alerts.bulk on the platform: a heartbeat writes 1 record/s, Flink's offset metric is ~13 s old.
    now = [0.0]
    flink, kafka = Flink(), Kafka()
    kafka.end["iff.alerts.bulk"] = {0: 1_000}
    metric = "Source__Kafka_Source.KafkaSourceReader.topic.iff_alerts_bulk.partition.0.currentOffset"

    def heartbeat():
        kafka.end["iff.alerts.bulk"][0] += 15
        flink.metrics["v-src"][metric] = kafka.end["iff.alerts.bulk"][0] - 1 - 13

    service = make_service(flink=flink, kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_min_records=1)
    answer = sampled(service, now, 300, grow=heartbeat)
    bulk = lag_by_topic(answer)["iff.alerts.bulk"]["consumers"][0]
    assert bulk["lag"] == 13 and bulk["behind"] is False
    # The fixture's other consumers stay 100 and 10 behind, which a minimum of 1 does count.
    assert {b["topic"] for b in answer["health"]["behind"]} == {"iff.alerts", "iff.ngsild.attributes"}


def test_a_stuck_reader_is_behind_after_the_samples(token_dir):
    now = [0.0]
    kafka = Kafka()

    def grow():
        kafka.end["iff.alerts"][0] += 500

    service = make_service(
        kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_samples=3, kafka_lag_staleness_s=30
    )
    c = client(service)
    seen = []
    for _ in range(8):
        grow()
        answer = c.get("/api/streaming/kafka/lag", params={"fresh": "true"}).json()
        seen.append(lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"])
        now[0] += 15
    # No sample 30 s old for the first two reads; then three in a row over the minimum.
    assert seen == [False, False, False, False, True, True, True, True]
    assert answer["health"]["status"] == "degraded"
    assert answer["health"]["behind"] == [
        {"topic": "iff.alerts", "kind": "group", "name": "alertakafkabridge", "lag": 56_683 + 4_000 - 56_583}
    ]


def test_a_lag_below_the_minimum_is_never_behind(token_dir):
    now = [0.0]
    kafka = Kafka()  # alertakafkabridge stays 100 behind
    service = make_service(kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_min_records=101)
    answer = sampled(service, now, 300)
    assert lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"] is False
    service = make_service(kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_min_records=100)
    answer = sampled(service, now, 300)
    assert lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"] is True


def test_a_reader_that_catches_up_starts_counting_again(token_dir):
    now = [0.0]
    kafka = Kafka()
    service = make_service(kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_min_records=50)
    assert lag_by_topic(sampled(service, now, 120))["iff.alerts"]["consumers"][0]["behind"] is True
    kafka.groups["alertakafkabridge"]["iff.alerts"][0] = 56_683
    answer = sampled(service, now, 15)
    assert lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"] is False
    kafka.groups["alertakafkabridge"]["iff.alerts"][0] = 56_583
    assert lag_by_topic(sampled(service, now, 15))["iff.alerts"]["consumers"][0]["behind"] is False


def test_cached_answers_do_not_count_as_samples(token_dir):
    now = [0.0]
    kafka = Kafka()
    service = make_service(
        kafka=kafka, token_dir=token_dir, clock=lambda: now[0], kafka_lag_min_records=50, health_cache_s=10
    )
    c = client(service)
    for _ in range(3):
        now[0] += 31
        c.get("/api/streaming/kafka/lag")
    for _ in range(5):
        answer = c.get("/api/streaming/kafka/lag").json()
    # Three reads: the first has no sample 30 s old, so two count; the cached answers add none.
    assert lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"] is False
    now[0] += 31
    answer = c.get("/api/streaming/kafka/lag").json()
    assert lag_by_topic(answer)["iff.alerts"]["consumers"][0]["behind"] is True


# Caching and methods


def test_readings_are_cached_unless_fresh(token_dir):
    now = [100.0]
    flink, kafka, kube = Flink(), Kafka(), Kube()
    service = make_service(
        flink=flink, kafka=kafka, kube=kube, token_dir=token_dir, clock=lambda: now[0], health_cache_s=10
    )
    c = client(service)
    c.get("/api/streaming/flink")
    c.get("/api/streaming/kafka/lag")
    seen, reads, kubed = len(flink.requests), kafka.reads, len(kube.requests)
    assert kubed > 0
    c.get("/api/streaming/flink")
    c.get("/api/streaming/kafka/lag")
    assert (len(flink.requests), kafka.reads, len(kube.requests)) == (seen, reads, kubed)
    c.get("/api/streaming/flink", params={"fresh": "true"})
    assert len(flink.requests) > seen
    now[0] += 11
    c.get("/api/streaming/kafka/lag")
    assert kafka.reads == reads + 1


@pytest.mark.parametrize(
    "path",
    [
        "/api/streaming/flink",
        "/api/streaming/kafka/lag",
        f"/api/streaming/flink/jobs/{CORE}/backpressure",
        f"/api/streaming/flink/jobs/{CORE}/exceptions",
    ],
)
def test_only_get(token_dir, path):
    flink, kube = Flink(), Kube()
    c = client(make_service(flink=flink, kube=kube, token_dir=token_dir))
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert c.request(method, path).status_code == 405
    assert not flink.requests and not kube.requests


def test_the_app_serves_the_routes(block_network):
    from app.main import create_app

    routes = set(create_app(make_settings()).openapi()["paths"])
    assert {
        "/api/streaming/flink",
        "/api/streaming/kafka/lag",
        "/api/streaming/flink/jobs/{job_id}/backpressure",
        "/api/streaming/flink/jobs/{job_id}/exceptions",
    } <= routes
