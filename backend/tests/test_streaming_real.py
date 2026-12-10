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
"""Kafka's admin API for consumer lag, against a real broker (TEST_KAFKA_BOOTSTRAP, e.g. localhost:9092)."""

import os
import uuid

import pytest
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.structs import OffsetAndMetadata

from app.streaming import AdminKafka
from tests.conftest import make_settings

SERVERS = os.environ.get("TEST_KAFKA_BOOTSTRAP", "")
pytestmark = [pytest.mark.services, pytest.mark.skipif(not SERVERS, reason="TEST_KAFKA_BOOTSTRAP not set")]


async def test_end_offsets_and_committed_offsets_of_a_group():
    topic, idle, group = f"xana.test.{uuid.uuid4().hex[:8]}", f"xana.idle.{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    admin = AIOKafkaAdminClient(bootstrap_servers=SERVERS)
    await admin.start()
    try:
        await admin.create_topics([NewTopic(topic, 2, 1), NewTopic(idle, 1, 1)])
    finally:
        await admin.close()
    producer = AIOKafkaProducer(bootstrap_servers=SERVERS)
    await producer.start()
    try:
        for _ in range(5):
            await producer.send_and_wait(topic, b"x", partition=0)
        await producer.send_and_wait(topic, b"x", partition=1)
    finally:
        await producer.stop()
    consumer = AIOKafkaConsumer(bootstrap_servers=SERVERS, group_id=group, enable_auto_commit=False)
    await consumer.start()
    try:
        consumer.assign([TopicPartition(topic, 0)])
        await consumer.commit({TopicPartition(topic, 0): OffsetAndMetadata(3, "")})
    finally:
        await consumer.stop()

    reading = await AdminKafka(make_settings(kafka_bootstrap_servers=SERVERS, health_timeout_s=10)).read([topic, idle])

    assert reading.end[topic] == {0: 5, 1: 1}
    assert reading.end[idle] == {0: 0}
    assert reading.groups[group] == {topic: {0: 3}}
