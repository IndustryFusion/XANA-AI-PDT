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
import logging

import pytest

from app.redact import RedactingFilter, Redactor, mask_url, redact_text, url_password


def test_mask_url():
    assert mask_url("postgresql://xana:pw123@db:5432/memory") == "postgresql://xana:***@db:5432/memory"
    assert mask_url("postgresql://xana@db/memory") == "postgresql://xana@db/memory"
    assert mask_url("http://host:9090") == "http://host:9090"


def test_url_password_decoded():
    assert url_password("postgresql://u:p%40ss@h/db") == "p@ss"
    assert url_password("postgresql://u@h/db") is None


def test_redactor_replaces_secrets():
    redact = Redactor(["topsecret", None, "abc"])
    assert redact("key topsecret and abc") == "key *** and abc"


def test_filter_redacts_message_args_and_exceptions():
    record_holder = []

    class Capture(logging.Handler):
        def emit(self, record):
            record_holder.append(self.format(record))

    logger = logging.getLogger("redact-test")
    handler = Capture()
    handler.addFilter(RedactingFilter(Redactor(["topsecret"])))
    logger.addHandler(handler)
    try:
        logger.warning("connect %s failed", "postgresql://u:topsecret@h/db")
        try:
            raise RuntimeError("bad topsecret")
        except RuntimeError:
            logger.exception("boom")
    finally:
        logger.removeHandler(handler)
    assert all("topsecret" not in line for line in record_holder)
    assert "***" in record_holder[0]


# ── Secret-looking values in free text (exception traces) ──────────────────


@pytest.mark.parametrize(
    ("text", "redacted"),
    [
        ("password=hunter22", "password=***"),
        ("PASSWORD: hunter22 next", "PASSWORD: *** next"),
        ("db.passwd = 'two words'", "db.passwd = ***"),
        ('client.secret="s3cr3t value"', "client.secret=***"),
        ("token=abc.def, other=1", "token=***, other=1"),
        ("api_key=K123;apiKey=K456&x=1", "api_key=***;apiKey=***&x=1"),
        ("ssl.truststore.password=changeit)", "ssl.truststore.password=***)"),
        (
            'sasl.jaas.config = org.apache.kafka.common.security.plain.PlainLoginModule required username="u" '
            'password="p";\n\tat next.Frame',
            "sasl.jaas.config = ***\n\tat next.Frame",
        ),
        ("jdbc:postgresql://admin:pw123@db:5432/x", "jdbc:postgresql://admin:***@db:5432/x"),
        ("jdbc:postgresql://db:5432/x?user=admin&password=pw123", "jdbc:postgresql://db:5432/x?user=***&password=***"),
        ("https://u:p4ss@broker.example/ctx", "https://u:***@broker.example/ctx"),
        ("Authorization: Bearer abcdefgh1234", "Authorization: Bearer ***"),
        ("Authorization: Basic dXNlcjpwYXNz", "Authorization: Basic ***"),
        ("header eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.sig end", "header *** end"),
    ],
)
def test_secret_looking_values_in_text_are_redacted_and_the_keys_kept(text, redacted):
    assert redact_text(text) == redacted


@pytest.mark.parametrize(
    "text",
    [
        "java.lang.IllegalStateException: Constraint record without an entity id",
        "\tat org.example.Validate.check(Validate.java:42)",
        "Timeout after 30000 ms; the password policy was not met",  # the word alone is no secret
        "key-by operator failed at offset 42",
    ],
)
def test_text_without_secrets_is_returned_unchanged(text):
    assert redact_text(text) == text


def test_a_mixed_trace_keeps_its_frames_and_loses_its_secrets():
    trace = (
        "org.apache.kafka.common.KafkaException: Failed to construct kafka consumer\n"
        "\tat org.apache.kafka.clients.consumer.KafkaConsumer.<init>(KafkaConsumer.java:820)\n"
        'Caused by: java.lang.IllegalArgumentException: sasl.jaas.config=PlainLoginModule required password="p1";\n'
        "\tat org.example.Connect.open(Connect.java:7) url=jdbc:mysql://root:p2@db/x token=p3\n"
    )
    redacted = redact_text(trace)
    assert all(secret not in redacted for secret in ('"p1"', "p2", "p3"))
    assert "KafkaConsumer.java:820" in redacted and "Connect.java:7" in redacted
    assert "sasl.jaas.config=***" in redacted and "root:***@db" in redacted and "token=***" in redacted
