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
"""Availability of the brokers is checked without the operator; the operator's access is reported apart from it and
never makes the platform degraded."""

import asyncio

import aiomqtt
import httpx
import pytest

from app.auth import acting_as
from app.events.subscription import ACTIVE, FAILED, NO_SERVICE_CLIENT, NOT_CONFIGURED, WAITING
from app.health import HealthService
from app.memory.migrate import Migrator
from tests.conftest import make_settings

TOKEN = "operator-token-value"
READER = {"read": True, "write": False, "read_role": "Factory-Admin or Factory-Reader on client scorpio",
          "write_role": "Factory-Admin on client scorpio"}  # fmt: skip
ADMIN = READER | {"write": True}
NO_ROLE = READER | {"read": False}


class Mqtt:
    made: list[dict] = []
    refuse = None

    def __init__(self, **kwargs):
        Mqtt.made.append(kwargs)

    async def __aenter__(self):
        if Mqtt.refuse is not None:
            raise aiomqtt.MqttCodeError(Mqtt.refuse)
        return self

    async def __aexit__(self, *args):
        return None


@pytest.fixture(autouse=True)
def fresh_mqtt():
    Mqtt.made, Mqtt.refuse = [], None


class Broker:
    """Scorpio as the checks see it: its health endpoint, and the types list that needs a token with a role."""

    def __init__(self, ready=200, types=200):
        self.ready, self.types, self.seen = ready, types, []

    def __call__(self, request):
        self.seen.append((request.url.path, request.headers.get("authorization")))
        if request.url.path == "/q/health/ready":
            body = {"status": "UP" if self.ready == 200 else "DOWN", "checks": [{"name": "Database", "status": "DOWN"}]}
            return httpx.Response(self.ready, json=body)
        if request.url.path == "/ngsi-ld/v1/types":
            return httpx.Response(self.types, json=[] if self.types == 200 else {"title": "no"})
        return httpx.Response(200, json={"boolean": True, "total": 0})


async def listening():
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


def service(broker, rights, *, token=TOKEN, signin=True, port=1, probes=None):
    s = make_settings(
        ngsi_url="http://scorpio:9090",
        mqtt_broker_url=f"mqtt://127.0.0.1:{port}",
        keycloak_url="http://keycloak" if signin else "",
    )
    return HealthService(
        s,
        Migrator(""),
        probes=probes,
        transport=httpx.MockTransport(broker),
        token=lambda: token,
        rights=lambda: rights,
        mqtt_client=Mqtt,
    )


def entry(report, cid):
    return next(a for a in report["access"] if a["id"] == cid)


# Availability -------------------------------------------------------------------------------------------------------


async def test_the_broker_is_available_by_its_health_endpoint_asked_without_a_token():
    broker = Broker()
    status, detail = await service(broker, NO_ROLE)._broker()
    assert status == "ok" and "scorpio:9090" in detail
    assert broker.seen == [("/q/health/ready", None)]


async def test_a_broker_that_is_not_ready_is_an_error_for_everyone():
    for rights in (NO_ROLE, ADMIN, None):
        status, detail = await service(Broker(ready=503), rights)._broker()
        assert status == "error" and "not ready" in detail and "Database" in detail


async def test_a_health_endpoint_behind_a_refusal_or_a_redirect_is_asked_without_it():
    for guarded in (401, 403, 302):
        broker = Broker(ready=guarded, types=401)
        status, _ = await service(broker, NO_ROLE)._broker()
        assert status == "ok"
        assert broker.seen[-1] == ("/ngsi-ld/v1/types", None)


async def test_a_broker_without_a_health_endpoint_is_available_when_it_answers_at_all():
    for answer, expected in ((401, "ok"), (403, "ok"), (200, "ok"), (500, "error")):
        broker = Broker(ready=404, types=answer)
        status, _ = await service(broker, NO_ROLE)._broker()
        assert status == expected
        assert broker.seen[-1] == ("/ngsi-ld/v1/types", None)


async def test_mqtt_is_available_when_it_can_be_reached_and_sends_no_credentials():
    server, port = await listening()
    async with server:
        status, detail = await service(Broker(), NO_ROLE, port=port)._mqtt()
    assert status == "ok" and f"127.0.0.1:{port}" in detail
    assert Mqtt.made == []


# Access -------------------------------------------------------------------------------------------------------------


async def test_without_a_read_role_access_says_so_and_the_platform_stays_healthy():
    broker = Broker()
    server, port = await listening()
    async with server:
        probes = {"broker": service(broker, NO_ROLE)._broker}
        report = await service(broker, NO_ROLE, port=port, probes=probes).report(fresh=True)
    assert report["overall"] == "ok"
    read, write, mqtt = entry(report, "broker_read"), entry(report, "broker_write"), entry(report, "mqtt_read")
    assert (read["status"], write["status"], mqtt["status"]) == ("no_role", "no_role", "no_role")
    assert "Factory-Admin or Factory-Reader on client scorpio" in read["detail"]
    assert "Factory-Admin on client scorpio" in write["detail"]
    # No probe with the operator's token, neither to the broker nor to MQTT.
    assert all(auth is None for _, auth in broker.seen) and Mqtt.made == []


async def test_a_reader_reads_and_may_not_write():
    broker = Broker()
    report = await service(broker, READER, probes={}).report(fresh=True)
    assert (entry(report, "broker_read")["status"], entry(report, "broker_write")["status"]) == ("ok", "no_role")
    assert entry(report, "mqtt_read")["status"] == "ok"
    assert ("/ngsi-ld/v1/types", f"Bearer {TOKEN}") in broker.seen
    assert Mqtt.made[0]["password"] == TOKEN
    assert TOKEN not in str(report)


async def test_an_admin_reads_and_writes():
    report = await service(Broker(), ADMIN, probes={}).report(fresh=True)
    assert {a["id"]: a["status"] for a in report["access"]} == {
        "broker_read": "ok",
        "broker_write": "ok",
        "mqtt_read": "ok",
    }


async def test_a_role_the_brokers_refuse_is_an_access_problem_not_an_outage():
    Mqtt.refuse = 135
    report = await service(Broker(types=403), READER, probes={"broker": lambda: _ok()}).report(fresh=True)
    assert report["overall"] == "ok"
    read, mqtt = entry(report, "broker_read"), entry(report, "mqtt_read")
    assert (read["status"], mqtt["status"]) == ("refused", "refused")
    assert "HTTP 403" in read["detail"] and "misconfiguration" in read["detail"]


async def _ok():
    return "ok", "fine"


async def test_nobody_signed_in():
    broker = Broker()
    report = await service(broker, None, token=None, probes={}).report(fresh=True)
    assert {a["status"] for a in report["access"]} == {"not_signed_in"}
    assert broker.seen == [] and Mqtt.made == []


async def test_without_sign_in_the_broker_decides():
    broker = Broker(types=200)
    report = await service(broker, None, token=None, signin=False, probes={}).report(fresh=True)
    assert entry(report, "broker_read")["status"] == "ok"
    assert entry(report, "broker_write")["status"] == "ok"
    assert broker.seen == [("/ngsi-ld/v1/types", None)]


async def test_an_unreachable_broker_leaves_access_unknown():
    def down(request):
        raise httpx.ConnectError("refused")

    Mqtt.refuse = 3
    report = await service(down, READER, probes={}).report(fresh=True)
    assert entry(report, "broker_read")["status"] == "unknown"
    assert entry(report, "mqtt_read")["status"] == "unknown"


async def test_access_is_checked_again_for_another_operator():
    rights = {"now": NO_ROLE}
    s = make_settings(ngsi_url="http://scorpio:9090", keycloak_url="http://keycloak")
    checks = HealthService(
        s, Migrator(""), probes={}, transport=httpx.MockTransport(Broker()), token=lambda: TOKEN,
        rights=lambda: rights["now"], mqtt_client=Mqtt,
    )  # fmt: skip
    assert entry(await checks.report(), "broker_read")["status"] == "no_role"
    rights["now"] = ADMIN
    assert entry(await checks.report(), "broker_read")["status"] == "ok"


async def test_another_operator_with_the_same_roles_is_not_given_the_first_ones_access():
    """Within the cache time, a second operator with the same roles must not see the first one's refusal."""

    def refuses_the_first(request):
        if request.url.path == "/ngsi-ld/v1/types" and request.headers.get("authorization") == "Bearer first":
            return httpx.Response(403, json={"title": "Forbidden"})
        return Broker()(request)

    who = {"token": "first", "rights": READER | {"operator": "operator-1"}}
    s = make_settings(ngsi_url="http://scorpio:9090", keycloak_url="http://keycloak", health_cache_s=60)
    checks = HealthService(
        s, Migrator(""), probes={}, transport=httpx.MockTransport(refuses_the_first), token=lambda: who["token"],
        rights=lambda: who["rights"], mqtt_client=Mqtt,
    )  # fmt: skip
    assert entry(await checks.report(), "broker_read")["status"] == "refused"
    who.update(token="second", rights=READER | {"operator": "operator-2"})
    assert entry(await checks.report(), "broker_read")["status"] == "ok"


async def test_access_returns_to_ok_once_the_broker_accepts_the_token():
    broker = Broker(types=403)
    checks = service(broker, ADMIN, probes={})
    assert entry(await checks.report(fresh=True), "broker_read")["status"] == "refused"
    broker.types = 200
    assert entry(await checks.report(fresh=True), "broker_read")["status"] == "ok"


class Watch:
    """The machine watch as the health report reads it."""

    def __init__(self, state, detail="d"):
        self.state, self.detail = state, detail


def with_watch(state, rights, detail="The context broker answered HTTP 403; trying again.", token=TOKEN):
    s = make_settings(ngsi_url="http://scorpio:9090", keycloak_url="http://keycloak")
    checks = HealthService(
        s, Migrator(""), transport=httpx.MockTransport(Broker()), token=lambda: token, rights=lambda: rights,
        mqtt_client=Mqtt, machine_watch=Watch(state, detail),
    )  # fmt: skip
    checks._probes = {"machine_events": checks._machine_events_check}
    return checks


def events_check(report):
    return next(c for c in report["checks"] if c["id"] == "machine_events")


async def test_access_lists_no_machine_events_entry_whatever_the_subscription():
    """The subscription never uses an operator's identity: whether it works is not the operator's access."""
    for state in (ACTIVE, FAILED, WAITING, NOT_CONFIGURED):
        for rights in (NO_ROLE, READER, ADMIN, None):
            report = await with_watch(state, rights, token=TOKEN if rights else None).report(fresh=True)
            assert "machine_events" not in {a["id"] for a in report["access"]}, (state, rights)


async def test_a_refused_subscription_shows_only_in_the_machine_events_check():
    detail = (
        "The context broker answered HTTP 403; trying again. The service identity lacks access to it: "
        "it needs Factory-Reader and Subscriber, or Factory-Admin, on client scorpio."
    )
    for rights in (NO_ROLE, READER, ADMIN):
        report = await with_watch(FAILED, rights, detail).report(fresh=True)
        assert (events_check(report)["status"], events_check(report)["detail"]) == ("error", detail)
        assert report["overall"] == "error"


async def test_active_machine_events_are_ok():
    report = await with_watch(ACTIVE, ADMIN, "Subscribed.").report(fresh=True)
    assert (report["overall"], events_check(report)["status"]) == ("ok", "ok")


async def test_without_a_service_client_under_sign_in_machine_events_are_off_and_do_not_count():
    detail = NO_SERVICE_CLIENT
    for rights in (NO_ROLE, READER, ADMIN, None):
        report = await with_watch(NOT_CONFIGURED, rights, detail, token=TOKEN if rights else None).report(fresh=True)
        assert (events_check(report)["status"], events_check(report)["detail"]) == ("ok", detail)
        assert report["overall"] == "ok"


async def test_two_operators_asking_within_the_cache_time_each_see_their_own_access():
    from tests.session_support import ADMIN as ADMIN_CLAIMS
    from tests.session_support import NOBODY, Realm, sign_in, store

    sessions = store(Realm(alice=ADMIN_CLAIMS, carol=NOBODY))
    alice = await sign_in(sessions, "alice")
    carol = await sign_in(sessions, "carol")
    broker = Broker()
    s = make_settings(ngsi_url="http://scorpio:9090", keycloak_url="http://keycloak", health_cache_s=60)
    checks = HealthService(
        s, Migrator(""), probes={}, transport=httpx.MockTransport(broker), token=sessions.token,
        rights=sessions.data_rights, mqtt_client=Mqtt,
    )  # fmt: skip
    for _ in range(2):
        with acting_as(alice):
            admins = await checks.report()
        with acting_as(carol):
            others = await checks.report()
        assert (entry(admins, "broker_read")["status"], entry(admins, "broker_write")["status"]) == ("ok", "ok")
        assert (entry(others, "broker_read")["status"], entry(others, "broker_write")["status"]) == (
            "no_role",
            "no_role",
        )
    # The broker saw alice's token only; carol's never, as she has no read role.
    assert {auth for path, auth in broker.seen if path == "/ngsi-ld/v1/types"} == {f"Bearer {alice.token()}"}
    await sessions.close()
