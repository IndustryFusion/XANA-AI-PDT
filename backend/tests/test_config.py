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
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import ConfigError, Settings, get_llm, load_settings, plain_http_warnings

BACKEND = Path(__file__).resolve().parents[1]


def test_defaults_without_environment():
    s = load_settings(_env_file=None)
    assert s.llm_provider == "ollama"
    assert s.llm_model == "llama3.1"
    assert s.decision_confidence_threshold == 0.9
    assert s.timescale_table == "attributes"


@pytest.mark.parametrize(
    ("variable", "value", "expected"),
    [
        ("DECISION_CONFIDENCE_THRESHOLD", "1.5", "DECISION_CONFIDENCE_THRESHOLD"),
        ("LLM_PROVIDER", "gemini", "LLM_PROVIDER"),
        ("TIMESCALE_TABLE", "x; drop table y", "TIMESCALE_TABLE"),
    ],
)
def test_invalid_setting_names_variable(monkeypatch, variable, value, expected):
    monkeypatch.setenv(variable, value)
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)
    assert expected in str(error.value)


def test_missing_cloud_key_is_named(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY is required"):
        load_settings(_env_file=None)


def test_invalid_secret_is_named_but_not_shown(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-very secret-value")
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)
    assert "OPENAI_API_KEY" in str(error.value)
    assert "secret-value" not in str(error.value)


def test_secrets_hidden_in_repr():
    s = load_settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="sk-ant-123456")
    assert "sk-ant-123456" not in repr(s)


def test_empty_values_count_as_unset(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("NGSI_TENANT", "")
    s = load_settings(_env_file=None)
    assert s.anthropic_api_key is None
    assert s.ngsi_tenant is None


def test_every_setting_is_documented():
    documented = set(re.findall(r"^([A-Z0-9_]+)=", (BACKEND / ".env.example").read_text(), re.M))
    assert documented == {name.upper() for name in Settings.model_fields}


def test_secret_variables_have_no_value_in_example():
    text = (BACKEND / ".env.example").read_text()
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        assert re.search(rf"^{name}=$", text, re.M)


def test_start_refused_with_message():
    env = {k: v for k, v in os.environ.items() if not k.isupper() or k in ("PATH", "HOME")}
    env["DECISION_CONFIDENCE_THRESHOLD"] = "1.5"
    result = subprocess.run(
        [sys.executable, "-m", "app"],
        cwd=BACKEND / "tests",
        env=env,  # noqa: S603
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2
    assert "DECISION_CONFIDENCE_THRESHOLD" in result.stderr


@pytest.mark.parametrize(
    ("provider", "extra", "class_name"),
    [
        ("ollama", {}, "ChatOllama"),
        ("anthropic", {"anthropic_api_key": "sk-ant-test"}, "ChatAnthropic"),
        ("openai", {"openai_api_key": "sk-test"}, "ChatOpenAI"),
        ("scripted", {}, "ScriptedChatModel"),
    ],
)
def test_llm_follows_configuration(provider, extra, class_name):
    s = Settings(_env_file=None, llm_provider=provider, llm_model="some-model", **extra)
    assert type(get_llm(s)).__name__ == class_name


def test_scripted_model_needs_no_network(block_network):
    from pydantic import BaseModel

    class Decision(BaseModel):
        root_cause: str
        confidence: float

    llm = get_llm(Settings(_env_file=None, llm_provider="scripted"))
    answer = llm.with_structured_output(Decision).invoke("Why is the spindle vibrating?")
    assert isinstance(answer, Decision)
    assert llm.invoke("hello").content


async def test_scripted_provider_asks_first_then_proposes(block_network):
    from xana_agent import InMemoryIncidentMemory, Outcome, RoundInput, Workflow
    from xana_agent.testing import FakeContextSource, FakeHistorySource, sample_entities, sample_history

    llm = get_llm(Settings(_env_file=None, llm_provider="scripted"))
    workflow = Workflow(
        llm, FakeContextSource(sample_entities()), FakeHistorySource(sample_history()), InMemoryIncidentMemory()
    )

    async def outcome(round_input):
        return [e async for e in workflow.analyse(round_input) if isinstance(e, Outcome)][0]

    machine = "urn:ngsi-ld:Machine:press-01"
    first = await outcome(RoundInput(machine_id=machine, issue="Noise"))
    second = await outcome(RoundInput(machine_id=machine, issue="Noise", round=2, clarifications=["Since Monday"]))
    assert (first.kind, second.kind) == ("awaiting_input", "awaiting_confirmation")


def test_openai_compatible_server_needs_no_key():
    s = load_settings(_env_file=None, llm_provider="openai", openai_base_url="http://ovms:8000/v3", llm_model="m")
    assert s.openai_api_key is None
    assert get_llm(s).openai_api_base == "http://ovms:8000/v3"


def test_openai_without_base_url_needs_a_key():
    with pytest.raises(ConfigError, match="OPENAI_API_KEY is required"):
        load_settings(_env_file=None, llm_provider="openai")


def test_ollama_gets_context_size_and_no_reasoning():
    llm = get_llm(load_settings(_env_file=None, llm_num_ctx=4096))
    assert llm.num_ctx == 4096
    assert llm.reasoning is False


def test_default_context_size():
    assert get_llm(load_settings(_env_file=None)).num_ctx == 32768


def test_invalid_context_size_is_named():
    with pytest.raises(ConfigError, match="LLM_NUM_CTX"):
        load_settings(_env_file=None, llm_num_ctx=0)


def test_display_name_defaults_to_the_provider():
    assert load_settings(_env_file=None).llm_label == "ollama"
    assert load_settings(_env_file=None, llm_provider_name="OpenVINO").llm_label == "OpenVINO"


def test_tracing_keys_come_together():
    with pytest.raises(ConfigError, match="LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY"):
        load_settings(_env_file=None, langfuse_public_key="pk")


def test_tracing_secret_is_redacted():
    s = load_settings(_env_file=None, langfuse_public_key="pk", langfuse_secret_key="sk-lf-secret")
    assert "sk-lf-secret" not in s.redactor()("key sk-lf-secret")


def test_database_tls_applies_to_both_urls():
    s = load_settings(
        _env_file=None,
        postgres_memory_url="postgresql://u:p@db:5432/memory",
        timescale_db_url="postgresql://u:p@db:5432/tsdb?application_name=x",
        postgres_sslmode="verify-full",
        postgres_sslrootcert="/certs/ca.crt",
    )
    assert s.postgres_memory_url.get_secret_value().endswith(
        "/memory?sslmode=verify-full&sslrootcert=%2Fcerts%2Fca.crt"
    )
    assert "application_name=x" in s.timescale_db_url.get_secret_value()
    assert "sslmode=verify-full" in s.timescale_db_url.get_secret_value()


def test_database_url_keeps_its_own_tls_mode():
    s = load_settings(
        _env_file=None, postgres_memory_url="postgresql://u@db/m?sslmode=disable", postgres_sslmode="require"
    )
    assert s.postgres_memory_url.get_secret_value() == "postgresql://u@db/m?sslmode=disable"


def test_no_tls_settings_leave_the_urls_alone():
    s = load_settings(_env_file=None, postgres_memory_url="postgresql://u:p@db/m")
    assert s.postgres_memory_url.get_secret_value() == "postgresql://u:p@db/m"


def test_invalid_tls_mode_is_named():
    with pytest.raises(ConfigError, match="POSTGRES_SSLMODE"):
        load_settings(_env_file=None, postgres_sslmode="maybe")


def test_sign_in_settings_have_defaults():
    s = load_settings(_env_file=None)
    assert s.keycloak_url is None
    assert (s.keycloak_realm, s.keycloak_client_id) == ("iff", "scorpio")


def test_the_configured_openai_key_is_used():
    llm = get_llm(Settings(_env_file=None, llm_provider="openai", llm_model="m", openai_api_key="sk-configured"))
    assert llm.openai_api_key.get_secret_value() == "sk-configured"


def test_a_server_without_a_key_gets_a_placeholder():
    llm = get_llm(Settings(_env_file=None, llm_provider="openai", llm_model="m", openai_base_url="http://ovms/v3"))
    assert llm.openai_api_key.get_secret_value() == "not-needed"
    assert llm.openai_api_base == "http://ovms/v3"


# User management (gh-196-tenant-user-management) ---------------------------------------------------------------------

ADMIN_SECRET = "xana-user-admin-s3cret"


def test_user_management_settings_have_defaults():
    s = load_settings(_env_file=None)
    assert (s.keycloak_user_admin_client_id, s.keycloak_user_admin_client_secret) == (None, None)
    assert (s.tenant_admin_role, s.keycloak_fuseki_client_id) == ("Tenant-Admin", "fuseki")


def test_user_management_client_id_without_its_secret_is_refused():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, keycloak_url="https://k/auth", keycloak_user_admin_client_id="xana-user-admin")
    assert "KEYCLOAK_USER_ADMIN_CLIENT_ID and KEYCLOAK_USER_ADMIN_CLIENT_SECRET must be set together" in str(
        error.value
    )


def test_user_management_secret_without_its_id_is_refused():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, keycloak_url="https://k/auth", keycloak_user_admin_client_secret=ADMIN_SECRET)
    assert "must be set together" in str(error.value)
    assert ADMIN_SECRET not in str(error.value)


def test_user_management_client_needs_an_identity_provider():
    with pytest.raises(ConfigError) as error:
        load_settings(
            _env_file=None,
            keycloak_user_admin_client_id="xana-user-admin",
            keycloak_user_admin_client_secret=ADMIN_SECRET,
        )
    assert "KEYCLOAK_URL is required when KEYCLOAK_USER_ADMIN_CLIENT_ID is set" in str(error.value)
    assert ADMIN_SECRET not in str(error.value)


def test_user_management_secret_is_never_printed_and_is_redacted(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_URL", "https://k/auth")
    monkeypatch.setenv("KEYCLOAK_OPERATOR_CLIENT_SECRET", OPERATOR_SECRET)
    monkeypatch.setenv("PUBLIC_URL", "https://xana.example.org")
    monkeypatch.setenv("KEYCLOAK_USER_ADMIN_CLIENT_ID", "xana-user-admin")
    monkeypatch.setenv("KEYCLOAK_USER_ADMIN_CLIENT_SECRET", ADMIN_SECRET)
    monkeypatch.setenv("TENANT_ADMIN_ROLE", "Factory-Superuser")
    monkeypatch.setenv("KEYCLOAK_FUSEKI_CLIENT_ID", "kb")
    s = load_settings(_env_file=None)
    assert s.keycloak_user_admin_client_secret.get_secret_value() == ADMIN_SECRET
    assert (s.tenant_admin_role, s.keycloak_fuseki_client_id) == ("Factory-Superuser", "kb")
    assert ADMIN_SECRET not in repr(s) and ADMIN_SECRET not in str(s)
    assert ADMIN_SECRET not in s.redactor()(f"secret={ADMIN_SECRET}")


@pytest.mark.parametrize("name", ["tenant_admin_role", "keycloak_fuseki_client_id"])
def test_user_management_names_must_not_be_empty(name):
    with pytest.raises(ConfigError, match=name.upper()):
        load_settings(_env_file=None, **{name: ""})


# Sign-in on the identity provider's page (gh-36-operator-sessions, decision 9) ---------------------------------------

OPERATOR_SECRET = "xana-operator-s3cret"
SIGN_IN = {"keycloak_url": "https://k/auth", "keycloak_operator_client_secret": OPERATOR_SECRET}


def test_the_operator_client_settings_have_defaults():
    s = load_settings(_env_file=None)
    assert s.keycloak_operator_client_id == "xana-operator"
    assert (s.keycloak_operator_client_secret, s.public_url, s.keycloak_public_url) == (None, None, None)
    assert s.keycloak_browser_url is None


def test_sign_in_needs_the_operator_clients_secret():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, keycloak_url="http://k/auth", public_url="https://xana.example.org")
    assert "KEYCLOAK_OPERATOR_CLIENT_SECRET is required when KEYCLOAK_URL is set" in str(error.value)


def test_sign_in_needs_xanas_address():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, **SIGN_IN)
    assert "PUBLIC_URL is required when KEYCLOAK_URL is set" in str(error.value)
    assert OPERATOR_SECRET not in str(error.value)


def test_complete_sign_in_settings():
    s = load_settings(
        _env_file=None,
        **SIGN_IN,
        public_url="https://xana.example.org/",
        keycloak_public_url="https://login.example.org/auth/",
        keycloak_operator_client_id="my-operators",
    )
    assert s.public_url == "https://xana.example.org"
    assert s.keycloak_browser_url == "https://login.example.org/auth"
    assert s.keycloak_operator_client_id == "my-operators"


def test_the_provider_as_browsers_reach_it_is_by_default_the_backends():
    s = load_settings(_env_file=None, **SIGN_IN, public_url="http://xana.local")
    assert s.keycloak_browser_url == "https://k/auth"


@pytest.mark.parametrize("name", ["public_url", "keycloak_public_url"])
@pytest.mark.parametrize(
    "value", ["javascript:alert(1)", "xana.example.org", "ftp://x/a", "https://x/?a=b", "https://x/#a", "https://"]
)
def test_browser_addresses_must_be_web_addresses_without_a_query(name, value):
    values = {**SIGN_IN, "public_url": "https://xana.example.org", name: value}
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, **values)
    assert f"{name.upper()}: must be an http or https address" in str(error.value)


def test_the_providers_browser_address_needs_an_identity_provider():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, keycloak_public_url="https://login.example.org")
    assert "KEYCLOAK_URL is required when KEYCLOAK_PUBLIC_URL is set" in str(error.value)


def test_the_operator_clients_secret_is_never_printed_and_is_redacted(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_URL", "http://keycloak:8080")
    monkeypatch.setenv("KEYCLOAK_OPERATOR_CLIENT_SECRET", OPERATOR_SECRET)
    monkeypatch.setenv("PUBLIC_URL", "http://localhost:5173")
    monkeypatch.setenv("KEYCLOAK_PUBLIC_URL", "http://localhost:8081")
    monkeypatch.setenv("KEYCLOAK_ALLOW_HTTP", "true")
    s = load_settings(_env_file=None)
    assert s.keycloak_operator_client_secret.get_secret_value() == OPERATOR_SECRET
    assert (s.public_url, s.keycloak_browser_url) == ("http://localhost:5173", "http://localhost:8081")
    assert OPERATOR_SECRET not in repr(s) and OPERATOR_SECRET not in str(s)
    assert OPERATOR_SECRET not in s.redactor()(f"client_secret={OPERATOR_SECRET}")


# The identity provider over HTTPS, XANA's address over plain HTTP (decisions 10 and 17) ----------------------------


def test_plain_http_to_the_provider_without_the_flag_refuses_to_start():
    with pytest.raises(ConfigError) as error:
        load_settings(
            _env_file=None,
            keycloak_url="http://keycloak:8080",
            keycloak_operator_client_secret=OPERATOR_SECRET,
            public_url="https://xana.example.org",
        )
    assert "KEYCLOAK_URL must be an https address unless KEYCLOAK_ALLOW_HTTP is true" in str(error.value)
    assert OPERATOR_SECRET not in str(error.value)


def test_the_browsers_address_of_the_provider_over_plain_http_refuses_to_start():
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None, **SIGN_IN, public_url="https://x.example", keycloak_public_url="http://login.x")
    assert "KEYCLOAK_PUBLIC_URL must be an https address unless KEYCLOAK_ALLOW_HTTP is true" in str(error.value)
    assert "KEYCLOAK_URL must" not in str(error.value)


def test_the_local_environment_without_the_flag_names_both_settings(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_URL", "http://keycloak:8080")
    monkeypatch.setenv("KEYCLOAK_OPERATOR_CLIENT_SECRET", OPERATOR_SECRET)
    monkeypatch.setenv("PUBLIC_URL", "http://localhost:5173")
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)
    assert "KEYCLOAK_URL" in str(error.value) and "KEYCLOAK_ALLOW_HTTP" in str(error.value)


def test_plain_http_with_the_flag_starts_and_warns():
    s = load_settings(
        _env_file=None,
        keycloak_url="http://keycloak:8080",
        keycloak_public_url="http://localhost:8081",
        keycloak_allow_http=True,
        keycloak_operator_client_secret=OPERATOR_SECRET,
        public_url="https://xana.example.org",
    )
    [warning] = plain_http_warnings(s)
    assert "KEYCLOAK_URL and KEYCLOAK_PUBLIC_URL use plain http" in warning
    assert "client secret and tokens cross the network unencrypted" in warning


def test_https_everywhere_gives_no_warning_and_needs_no_flag():
    s = load_settings(_env_file=None, **SIGN_IN, public_url="https://xana.example.org")
    assert s.keycloak_allow_http is False
    assert plain_http_warnings(s) == []


def test_an_http_public_url_warns_at_every_start():
    s = load_settings(_env_file=None, **SIGN_IN, public_url="http://localhost:5173")
    [warning] = plain_http_warnings(s)
    assert "PUBLIC_URL uses plain http" in warning
    assert "session cookie and the sign-in code are not encrypted" in warning


def test_without_sign_in_nothing_is_warned():
    assert plain_http_warnings(load_settings(_env_file=None, public_url="http://localhost:5173")) == []


def test_the_warnings_reach_the_log_at_start(caplog):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import make_settings

    settings = make_settings(keycloak_url="http://keycloak:8080", llm_provider="scripted")
    with caplog.at_level(logging.WARNING), TestClient(create_app(settings)):
        pass
    assert "PUBLIC_URL uses plain http" in caplog.text
    assert "KEYCLOAK_URL use" in caplog.text
