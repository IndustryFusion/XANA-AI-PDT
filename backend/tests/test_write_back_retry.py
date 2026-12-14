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
"""An edit that writes an attribute back whole keeps a device update made before its re-check (#103).

The broker can't write on a condition, so XANA reads the attribute again just before it writes. When it changed,
the edit is applied again to what was read the second time, a bounded number of times; then the edit is refused,
and the operator is told, instead of overwriting the device's update. An update between the re-check and the
write can still be lost: the broker has no conditional write.
"""

import httpx
import pytest

from app.errors import Refused
from app.ngsi.broker import ContextBroker
from tests.conftest import make_settings
from tests.explorer_support import IRI, MACHINE, Broker

TEMP = f"{IRI}temp"
MANY = f"{IRI}many"


class Device:
    """The broker, and a device that writes to the machine right after XANA has read it: after the first read
    only, or after every read."""

    def __init__(self, change, every: bool = False) -> None:
        self.broker = Broker()
        self.change = change
        self.every = every
        self.reads = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        response = self.broker(request)
        if request.method == "GET" and request.url.path.endswith(f"/entities/{MACHINE}"):
            self.reads += 1
            if self.every or self.reads == 1:
                self.change(self.broker.entities[MACHINE], self.reads)
        return response

    def writes(self) -> list[httpx.Request]:
        return [r for r in self.broker.requests if r.method in ("POST", "PATCH", "PUT", "DELETE")]


def temp_measured(entity: dict, n: int) -> None:
    entity[TEMP]["value"] = 42 + n
    entity[TEMP]["observedAt"] = f"2026-12-14T10:00:0{n}Z"


def client(device: Device) -> ContextBroker:
    return ContextBroker(
        make_settings(ngsi_url="http://broker.test:9090"), lambda: None, transport=httpx.MockTransport(device)
    )


async def test_an_edit_at_a_path_keeps_a_device_update_made_after_the_read():
    device = Device(temp_measured)
    await client(device).update_at_path(MACHINE, TEMP, [f"{IRI}limit"], {"value": 100})
    temp = device.broker.entities[MACHINE][TEMP]
    assert temp["value"] == 43 and temp["observedAt"] == "2026-12-14T10:00:01Z"
    assert temp[f"{IRI}limit"]["value"] == 100


async def test_a_sub_attribute_added_keeps_a_device_update_made_after_the_read():
    device = Device(temp_measured)
    await client(device).append_at_path(MACHINE, TEMP, [], {f"{IRI}high": {"type": "Property", "value": 7}})
    temp = device.broker.entities[MACHINE][TEMP]
    assert temp["value"] == 43
    assert temp[f"{IRI}high"]["value"] == 7


async def test_deleting_an_instance_keeps_a_device_update_of_another_one():
    def other_instance(entity: dict, n: int) -> None:
        entity[MANY][1]["value"] = 5

    device = Device(other_instance)
    await client(device).delete_instance(MACHINE, MANY, "urn:d:1")
    many = device.broker.entities[MACHINE][MANY]
    assert [i["datasetId"] for i in (many if isinstance(many, list) else [many])] == ["urn:d:2"]
    assert (many[0] if isinstance(many, list) else many)["value"] == 5


async def test_an_attribute_written_whole_keeps_a_device_update_of_its_sub_attribute():
    def low_measured(entity: dict, n: int) -> None:
        entity[TEMP][f"{IRI}low"]["value"] = 3

    device = Device(low_measured)
    await client(device).update_attributes(MACHINE, {TEMP: {"value": 50}}, exact=True)
    temp = device.broker.entities[MACHINE][TEMP]
    assert temp["value"] == 50
    assert temp[f"{IRI}low"]["value"] == 3


async def test_an_attribute_that_keeps_changing_is_not_overwritten_and_the_operator_is_told():
    device = Device(temp_measured, every=True)
    with pytest.raises(Refused) as refused:
        await client(device).update_at_path(MACHINE, TEMP, [f"{IRI}limit"], {"value": 100})
    assert refused.value.kind == "conflict"
    assert "changed while" in str(refused.value).lower() or "changed while" in refused.value.args[0].lower()
    assert device.writes() == []
    assert device.broker.entities[MACHINE][TEMP][f"{IRI}limit"]["value"] == 99
