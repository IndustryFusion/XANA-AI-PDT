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
import json

import httpx
import pytest

from xana_agent.sources import NgsiContextSource, SourceUnavailable
from xana_agent.sources.ngsi import compact
from xana_agent.testing import MACHINE_ID, sample_entities


class StubBroker:
    """An NGSI-LD broker answering from a list of entities; records every request."""

    def __init__(self, entities, status=None):
        self.entities = {e["id"]: e for e in entities}
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status:
            return httpx.Response(self.status)
        path = request.url.path
        if path.startswith("/ngsi-ld/v1/entities/"):
            entity = self.entities.get(path.removeprefix("/ngsi-ld/v1/entities/"))
            return httpx.Response(200, json=entity) if entity else httpx.Response(404)
        if request.url.params.get("type") == "*":
            start, limit = (int(request.url.params[key]) for key in ("offset", "limit"))
            return httpx.Response(200, json=list(self.entities.values())[start : start + limit])
        name, _, target = request.url.params["q"].partition("==")
        target = json.loads(target)
        found = [e for e in self.entities.values() if (e.get(name) or {}).get("object") == target]
        return httpx.Response(200, json=found[: int(request.url.params["limit"])])


def source(broker, **kwargs):
    return NgsiContextSource("http://broker:9090", transport=httpx.MockTransport(broker), **kwargs)


async def test_get_returns_the_entity():
    broker = StubBroker(sample_entities())
    entity = await source(broker).get(MACHINE_ID)
    assert entity["type"] == "Machine"
    assert broker.requests[0].url.path == f"/ngsi-ld/v1/entities/{MACHINE_ID}"


async def test_missing_entity_is_none():
    assert await source(StubBroker([])).get("urn:ngsi-ld:Machine:nope") is None


async def test_unreachable_broker_raises_source_unavailable():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(SourceUnavailable, match="not reachable"):
        await source(refuse).get(MACHINE_ID)


async def test_broker_error_raises_source_unavailable():
    with pytest.raises(SourceUnavailable, match="HTTP 500"):
        await source(StubBroker([], status=500)).get(MACHINE_ID)


async def test_related_follows_relationships_in_both_directions():
    broker = StubBroker(sample_entities())
    ngsi = source(broker)
    related = await ngsi.related(await ngsi.get(MACHINE_ID), limit=19)
    ids = {e["id"] for e in related}
    assert ids == {
        "urn:ngsi-ld:ProductionLine:line-1",  # the machine's partOf
        "urn:ngsi-ld:Component:press-01-pump",  # partOf pointing to the machine
        "urn:ngsi-ld:Component:press-01-cylinder",
        "urn:ngsi-ld:Sensor:press-01-oil-temperature",  # measures pointing to the machine
    }
    assert "urn:ngsi-ld:Machine:press-02" not in ids


async def test_related_is_capped():
    machine = {"id": "urn:m", "type": "Machine"}
    parts = [
        {"id": f"urn:p{i}", "type": "Component", "partOf": {"type": "Relationship", "object": "urn:m"}}
        for i in range(30)
    ]
    related = await source(StubBroker([machine, *parts])).related(machine, limit=19)
    assert len(related) == 19


async def test_tenant_header_is_sent():
    broker = StubBroker(sample_entities())
    await source(broker, tenant="plant-north").get(MACHINE_ID)
    assert broker.requests[0].headers["NGSILD-Tenant"] == "plant-north"


async def test_only_get_requests_are_sent():
    broker = StubBroker(sample_entities())
    ngsi = source(broker)
    await ngsi.related(await ngsi.get(MACHINE_ID), limit=19)
    assert {r.method for r in broker.requests} == {"GET"}


async def test_context_goes_in_a_link_header_on_every_read():
    broker = StubBroker(sample_entities())
    source = NgsiContextSource(
        "http://broker.test", context_url="https://contexts.example/c.jsonld", transport=httpx.MockTransport(broker)
    )
    machine = await source.get(MACHINE_ID)
    await source.related(machine, 5)
    assert broker.requests
    assert all("https://contexts.example/c.jsonld" in r.headers["Link"] for r in broker.requests)


async def test_only_reads_are_sent_with_a_context():
    broker = StubBroker(sample_entities())
    source = NgsiContextSource("http://broker.test", context_url="u:c", transport=httpx.MockTransport(broker))
    await source.related(await source.get(MACHINE_ID), 5)
    assert {r.method for r in broker.requests} == {"GET"}


BASE = "https://example.com/base/v0.1/"
FILTER = {"id": "urn:filter", "type": BASE + "airFilter", BASE + "state": {"type": "Property", "value": "ON"}}
CUTTER = {
    "id": "urn:cutter",
    "type": BASE + "laserCutter",
    BASE + "hasFilter": {"type": "Relationship", "object": "urn:filter"},
}


async def test_an_entity_pointing_here_is_related_whatever_the_relationship_is_called():
    related = await source(StubBroker([FILTER, CUTTER, {"id": "urn:x", "type": "T"}])).related(FILTER, 19)
    assert [e["id"] for e in related] == ["urn:cutter"]


async def test_the_search_for_links_reads_every_page_and_stops_at_its_bound(monkeypatch):
    monkeypatch.setattr("xana_agent.sources.ngsi.SCAN_PAGE", 2)
    others = [{"id": f"urn:{n}", "type": "T"} for n in range(5)]
    broker = StubBroker([FILTER, *others, CUTTER])
    assert [e["id"] for e in await source(broker).related(FILTER, 19)] == ["urn:cutter"]
    monkeypatch.setattr("xana_agent.sources.ngsi.MAX_SCANNED", 4)
    assert await source(broker).related(FILTER, 19) == []


async def test_entities_are_found_by_type_name_or_value():
    ngsi = source(StubBroker([FILTER, CUTTER]))
    assert [e["id"] for e in await ngsi.find("LaserCutter", None, 5)] == ["urn:cutter"]
    assert [e["id"] for e in await ngsi.find(BASE + "airFilter", "on", 5)] == ["urn:filter"]
    assert await ngsi.find("airFilter", "OFF", 5) == []
    assert len(await ngsi.find(None, None, 1)) == 1


def test_an_entity_for_the_model_has_short_names_values_units_and_links():
    entity = {
        "id": "urn:m",
        "type": [BASE + "a", BASE + "b"],
        "@context": "https://example.com/c",
        BASE + "temperature": {"type": "Property", "value": 4, "unitCode": "CEL", "observedAt": "2026-01-01T00:00:00Z"},
        BASE + "hasFilter": [
            {"type": "Relationship", "object": "urn:f1"},
            {"type": "Relationship", "object": "urn:f2"},
        ],
        BASE + "x/speed": {"type": "Property", "value": 1},
        BASE + "y/speed": {"type": "Property", "value": 2},
        BASE + "config": {"type": "JsonProperty", "json": {"a": 1}},
    }
    assert compact(entity) == {
        "id": "urn:m",
        "type": ["a", "b"],
        "temperature": {"value": 4, "unit": "CEL", "at": "2026-01-01T00:00:00Z"},
        "hasFilter": [{"refers_to": "urn:f1"}, {"refers_to": "urn:f2"}],
        BASE + "x/speed": 1,
        BASE + "y/speed": 2,
        "config": {"a": 1},
    }


@pytest.mark.parametrize("wanted", ["laserCutter", "LaserCutter", "laser cutter", "Laser cutters"])
async def test_a_type_is_found_as_people_write_it_also_as_a_text(wanted):
    ngsi = source(StubBroker([FILTER, CUTTER]))
    assert [e["id"] for e in await ngsi.find(wanted, None, 5)] == ["urn:cutter"]
    assert [e["id"] for e in await ngsi.find(None, wanted, 5)] == ["urn:cutter"]
