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
"""Operator sessions against the real Keycloak of the local environment's `auth` profile: what a stand-in for the
provider can't show, since it decides itself which tokens it accepts and which sessions its tokens belong to.

Needs TEST_KEYCLOAK_URL, the address Keycloak names as its issuer (`http://localhost:8081`). With
TEST_KEYCLOAK_INTERNAL_URL also another address of the same Keycloak, as the backend's container has.
"""

from __future__ import annotations

import os

import pytest

from app.auth import SESSION_IDLE, KeycloakSession
from tests.conftest import make_settings
from tests.keycloak_flow import OPERATOR_CLIENT, store_sign_in

KEYCLOAK = os.environ.get("TEST_KEYCLOAK_URL")
INTERNAL = os.environ.get("TEST_KEYCLOAK_INTERNAL_URL")
pytestmark = [pytest.mark.services, pytest.mark.skipif(not KEYCLOAK, reason="TEST_KEYCLOAK_URL not set")]


@pytest.fixture(params=["one address", "two addresses"])
async def sessions(request):
    addresses = {"keycloak_url": KEYCLOAK}
    if request.param == "two addresses":
        if not INTERNAL:
            pytest.skip("TEST_KEYCLOAK_INTERNAL_URL not set")
        addresses = {"keycloak_url": INTERNAL, "keycloak_public_url": KEYCLOAK}
    store = KeycloakSession(make_settings(keycloak_realm="iff", **addresses, **OPERATOR_CLIENT))
    yield store
    await store.close()


async def test_a_session_is_refreshed(sessions):
    session = await store_sign_in(sessions, "operator", "operator")
    before = session.token()
    assert await session._refresh() == "granted"
    assert session.valid and session.token() != before


async def test_signing_in_again_in_one_browser_keeps_the_new_session_alive(sessions):
    browser: dict[str, str] = {}
    first = await store_sign_in(sessions, "operator", "operator", jar=browser)
    second = await store_sign_in(sessions, "operator", "operator", jar=browser, replacing=first.id)
    assert first.ended and second.valid
    assert first.provider_session == second.provider_session  # Keycloak answered from its session in this browser
    assert await second._refresh() == "granted"


async def test_the_session_of_a_second_tab_outlives_the_first_ones_limit(sessions):
    browser: dict[str, str] = {}
    orphan = await store_sign_in(sessions, "operator", "operator", jar=browser)
    used = await store_sign_in(sessions, "operator", "operator", jar=browser)
    await sessions.expire(orphan, SESSION_IDLE)
    assert await used._refresh() == "granted"


async def test_a_sign_out_ends_the_session_at_keycloak(sessions):
    browser: dict[str, str] = {}
    session = await store_sign_in(sessions, "operator", "operator", jar=browser)
    other = await store_sign_in(sessions, "operator", "operator", jar=browser)
    await sessions.logout(session)
    assert await other._refresh() == "refused"  # the tokens of the same Keycloak session are no longer accepted
