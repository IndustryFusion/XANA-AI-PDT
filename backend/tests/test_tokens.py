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
"""Verified tokens and the provider's keys (gh-36-operator-sessions, decision 10): every negative case of *Verified
tokens*, *The ID token's checks* and *The provider's keys*, with keys made here and tokens signed with PyJWT."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization

from app.events.identity import ServiceIdentity
from app.tokens import KeyCache, KeysUnavailable, TokenRejected, TokenVerifier, certs_url, realm_issuers
from tests.conftest import make_settings
from tests.session_support import URL, Realm, sign_in, store
from tests.token_support import KEY, KID, OTHER_KEY, claims_for, jwks, new_key, sign, unsigned

ISSUER = f"{URL}/realms/iff"
CLIENT = "xana-operator"


class Keys:
    """The realm's published keys, as a fake `certs` endpoint; counts fetches, and can be down."""

    def __init__(self, *keys):
        self.answer = jwks(*keys)
        self.fetches = 0
        self.down = False

    def __call__(self, request):
        self.fetches += 1
        if self.down:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json=self.answer)


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def verifier(keys=None, clock=None):
    keys = keys or Keys()
    client = httpx.AsyncClient(transport=httpx.MockTransport(keys))
    cache = KeyCache(certs_url(URL, "iff"), lambda: client, clock or Clock())
    return TokenVerifier(cache, realm_issuers(URL, "http://localhost:8081", "iff")), keys


def access(**claims):
    return claims_for(ISSUER, "Bearer", CLIENT, **claims)


async def verified_access(token, keys=None):
    check, _ = verifier(keys)
    return await check.verify(token, typ="Bearer", azp=CLIENT)


# Verified tokens --------------------------------------------------------------------------------------------------


async def test_a_token_signed_by_a_published_key_is_accepted():
    claims = await verified_access(sign(access(sub="id-alice")))
    assert claims["sub"] == "id-alice"


async def test_the_issuer_may_be_the_address_browsers_reach():
    check, _ = verifier()
    token = sign(claims_for("http://localhost:8081/realms/iff", "Bearer", CLIENT))
    assert (await check.verify(token, typ="Bearer", azp=CLIENT))["iss"] == "http://localhost:8081/realms/iff"


async def test_a_bad_signature_is_refused():
    forged = sign(access(), key=OTHER_KEY)  # names the published kid, signed by another key
    with pytest.raises(TokenRejected, match="signature"):
        await verified_access(forged)


async def test_an_altered_payload_is_refused():
    header, payload, signature = sign(access(sub="id-alice")).split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["sub"] = "id-mallory"
    changed = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    with pytest.raises(TokenRejected):
        await verified_access(f"{header}.{changed}.{signature}")


async def test_alg_none_without_a_signature_is_refused_before_any_key():
    keys = Keys()
    with pytest.raises(TokenRejected, match="algorithm none"):
        await verified_access(unsigned(access()), keys)
    assert keys.fetches == 0


async def test_hs256_signed_with_the_public_key_as_secret_is_refused_before_any_key():
    public_pem = KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    header = {"alg": "HS256", "typ": "JWT", "kid": KID}

    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    signing_input = f"{part(header)}.{part(access())}"
    mac = hmac.new(public_pem, signing_input.encode(), hashlib.sha256).digest()
    forged = f"{signing_input}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"
    keys = Keys()
    with pytest.raises(TokenRejected, match="algorithm HS256"):
        await verified_access(forged, keys)
    assert keys.fetches == 0


@pytest.mark.parametrize("algorithm", ["PS256", "RS512", "RS384"])
async def test_another_rsa_algorithm_signed_by_the_published_key_is_refused(algorithm):
    keys = Keys()
    with pytest.raises(TokenRejected, match=f"algorithm {algorithm}"):
        await verified_access(sign(access(), algorithm=algorithm), keys)
    assert keys.fetches == 0


async def test_an_unknown_key_fetches_the_keys_once_more_then_refuses():
    check, keys = verifier()
    await check.verify(sign(access()), typ="Bearer", azp=CLIENT)
    assert keys.fetches == 1
    stranger = new_key()
    with pytest.raises(TokenRejected, match="not one the identity provider publishes"):
        await check.verify(sign(access(), key=stranger, kid="unknown"), typ="Bearer", azp=CLIENT)
    assert keys.fetches == 1  # within 60 seconds of the last fetch: no other fetch


async def test_a_token_without_a_kid_is_refused():
    with pytest.raises(TokenRejected, match="names no key"):
        await verified_access(sign(access(), kid=None))


async def test_the_encryption_key_never_verifies_a_signature():
    with pytest.raises(TokenRejected, match="not one the identity provider publishes"):
        await verified_access(sign(access(), key=OTHER_KEY, kid="enc-key"))


async def test_an_expired_token_is_refused():
    past = time.time() - 400
    with pytest.raises(TokenRejected, match="expired"):
        await verified_access(sign(access(now=past)))  # expired 100 seconds ago


async def test_an_expiry_within_the_leeway_is_accepted():
    assert await verified_access(sign(access(now=time.time() - 320)))  # expired 20 seconds ago


@pytest.mark.parametrize("claim", ["iat", "nbf"])
async def test_a_token_from_the_future_is_refused(claim):
    claims = access()
    claims[claim] = int(time.time()) + 120
    with pytest.raises(TokenRejected, match="not valid yet"):
        await verified_access(sign(claims))


async def test_iat_within_the_leeway_is_accepted():
    claims = access()
    claims["iat"] = int(time.time()) + 20
    assert await verified_access(sign(claims))


@pytest.mark.parametrize("missing", ["exp", "iat", "iss"])
async def test_a_token_without_its_times_or_issuer_is_refused(missing):
    claims = access()
    del claims[missing]
    with pytest.raises(TokenRejected):
        await verified_access(sign(claims))


@pytest.mark.parametrize(
    "issuer", ["http://keycloak.test/auth/realms/other", "https://evil.example/auth/realms/iff", "", "iff"]
)
async def test_another_issuer_is_refused_and_named(issuer, caplog):
    with pytest.raises(TokenRejected) as refused:
        await verified_access(sign(claims_for(issuer, "Bearer", CLIENT)))
    if issuer:
        assert "issuer" in str(refused.value)


async def test_an_id_token_as_access_token_is_refused():
    with pytest.raises(TokenRejected, match="type Bearer"):
        await verified_access(sign(claims_for(ISSUER, "ID", CLIENT, aud=CLIENT)))


async def test_an_access_token_of_another_client_is_refused():
    with pytest.raises(TokenRejected, match="another client"):
        await verified_access(sign(claims_for(ISSUER, "Bearer", "scorpio")))


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"aud": "scorpio"}, "not for this client"),
        ({"aud": ["scorpio", "account"]}, "not for this client"),
        ({"azp": "scorpio"}, "another client"),
        ({"typ": "Bearer"}, "type ID"),
        ({"nonce": "another"}, "nonce"),
    ],
)
async def test_the_id_tokens_checks(changes, why):
    check, _ = verifier()
    claims = {**claims_for(ISSUER, "ID", CLIENT, aud=CLIENT, nonce="the-nonce"), **changes}
    with pytest.raises(TokenRejected, match=why):
        await check.verify(sign(claims), typ="ID", azp=CLIENT, audience=CLIENT, nonce="the-nonce")


async def test_an_id_token_with_several_audiences_and_the_client_as_azp_is_accepted():
    check, _ = verifier()
    claims = claims_for(ISSUER, "ID", CLIENT, aud=[CLIENT, "account"], nonce="n")
    assert await check.verify(sign(claims), typ="ID", azp=CLIENT, audience=CLIENT, nonce="n")


@pytest.mark.parametrize("payload", [b"[1, 2]", b'"text"', b"3", b"not json"])
async def test_a_signed_token_whose_claims_are_not_an_object_is_refused(payload):
    header = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "kid": KID}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    signature = jwt.algorithms.RSAAlgorithm(jwt.algorithms.RSAAlgorithm.SHA256).sign(f"{header}.{body}".encode(), KEY)
    token = f"{header}.{body}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"
    with pytest.raises(TokenRejected):
        await verified_access(token)


@pytest.mark.parametrize("token", ["", "a.b", "not a token", "a.b.c.d"])
async def test_what_is_no_jwt_is_refused(token):
    with pytest.raises(TokenRejected):
        await verified_access(token)


# The provider's keys ----------------------------------------------------------------------------------------------


async def test_key_rotation_fetches_the_keys_again_and_accepts_the_new_key():
    clock = Clock()
    keys = Keys()
    check, _ = verifier(keys, clock)
    await check.verify(sign(access()), typ="Bearer", azp=CLIENT)
    rotated = new_key()
    keys.answer = jwks((KEY, KID), (rotated, "rotated"))
    clock.now += 61
    assert await check.verify(sign(access(), key=rotated, kid="rotated"), typ="Bearer", azp=CLIENT)
    assert keys.fetches == 2


async def test_many_unknown_keys_fetch_at_most_once_a_minute():
    clock = Clock()
    check, keys = verifier(clock=clock)
    stranger = new_key()
    for number in range(20):
        with pytest.raises(TokenRejected):
            await check.verify(sign(access(), key=stranger, kid=f"unknown-{number}"), typ="Bearer", azp=CLIENT)
        clock.now += 2
    assert keys.fetches == 1  # 40 seconds: the first need only
    clock.now += 30
    with pytest.raises(TokenRejected):
        await check.verify(sign(access(), key=stranger, kid="unknown-again"), typ="Bearer", azp=CLIENT)
    assert keys.fetches == 2


async def test_a_removed_key_is_refused_once_the_keys_are_an_hour_old():
    clock = Clock()
    keys = Keys()
    check, _ = verifier(keys, clock)
    token = sign(access())
    await check.verify(token, typ="Bearer", azp=CLIENT)
    keys.answer = jwks((new_key(), "the-new-one"))  # the provider no longer publishes the old key
    clock.now += 3599
    assert await check.verify(token, typ="Bearer", azp=CLIENT)  # within the hour: still known
    clock.now += 2
    with pytest.raises(TokenRejected, match="not one the identity provider publishes"):
        await check.verify(token, typ="Bearer", azp=CLIENT)


async def test_keys_unreachable_with_none_known_is_keys_unavailable():
    keys = Keys()
    keys.down = True
    check, _ = verifier(keys)
    with pytest.raises(KeysUnavailable):
        await check.verify(sign(access()), typ="Bearer", azp=CLIENT)


async def test_keys_unreachable_later_keep_the_known_keys(caplog):
    clock = Clock()
    keys = Keys()
    check, _ = verifier(keys, clock)
    token = sign(access())
    await check.verify(token, typ="Bearer", azp=CLIENT)
    keys.down = True
    clock.now += 3700  # the keys are old: a fetch is due, and fails
    with caplog.at_level(logging.WARNING):
        assert await check.verify(token, typ="Bearer", azp=CLIENT)
    assert keys.fetches == 2 and "could not be fetched" in caplog.text


@pytest.mark.parametrize(
    "answer",
    [
        lambda r: httpx.Response(500),
        lambda r: httpx.Response(200, text="not json"),
        lambda r: httpx.Response(200, json={"keys": "none"}),
        lambda r: httpx.Response(200, json=["no", "object"]),
    ],
)
async def test_an_unusable_key_answer_is_a_failed_fetch(answer):
    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    check = TokenVerifier(KeyCache(certs_url(URL, "iff"), lambda: client), {ISSUER})
    with pytest.raises(KeysUnavailable):
        await check.verify(sign(access()), typ="Bearer", azp=CLIENT)


async def test_unusable_published_keys_are_skipped():
    keys = Keys()
    keys.answer = {
        "keys": [{"kty": "RSA", "kid": "broken", "n": "x"}, {"kty": "EC", "kid": "ec"}, "junk", *jwks()["keys"]]
    }
    assert await verified_access(sign(access()), keys)


# At the sign-in, the refresh and the service identity ------------------------------------------------------------


async def test_keys_unreachable_at_the_sign_in_end_it_on_unavailable():
    from app.auth import SignInFailed

    realm = Realm()
    realm.keys_down = True
    s = store(realm)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "alice")
    assert refused.value.kind == "unavailable"
    assert s.count == 0
    await s.close()


async def test_a_certificate_that_does_not_verify_ends_the_sign_in_on_unavailable():
    from app.auth import KeycloakSession, SignInFailed

    def untrusted(request):
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")

    settings = make_settings(keycloak_url="https://keycloak.example.org/auth", public_url="https://xana.example.org")
    s = KeycloakSession(settings, transport=httpx.MockTransport(untrusted))
    sealed, address = s.begin_sign_in()
    from tests.session_support import make_code, query

    given = query(address)
    with pytest.raises(SignInFailed) as refused:
        await s.complete_sign_in(sealed, given["state"], make_code("alice", given["nonce"], given["code_challenge"]))
    assert refused.value.kind == "unavailable"
    await s.close()


def test_the_backends_http_clients_verify_certificates():
    from app.auth import KeycloakSession

    settings = make_settings(
        keycloak_url="https://keycloak.example.org/auth",
        public_url="https://xana.example.org",
        keycloak_service_client_id="xana",
        keycloak_service_client_secret="s",
    )
    for client in (KeycloakSession(settings).http(), ServiceIdentity(settings).http()):
        transport = client._transport
        context = getattr(getattr(transport, "_pool", None), "_ssl_context", None)
        assert context is not None and context.verify_mode.name == "CERT_REQUIRED"


@pytest.mark.parametrize(
    "claims",
    [
        {"alg_none": True},
        {"azp": "another-client"},
        {"typ": "ID"},
        {"iss": "https://evil.example/realms/iff"},
        {"expired": True},
        {"signed_by_another_key": True},
    ],
)
async def test_a_failing_service_token_counts_as_no_token(claims):
    issuer = "http://keycloak/auth/realms/iff"
    base = claims_for(issuer, "Bearer", "xana-events")
    if claims.get("expired"):
        base = claims_for(issuer, "Bearer", "xana-events", now=time.time() - 1000)
    else:
        base.update({k: v for k, v in claims.items() if k in ("azp", "typ", "iss")})
    if claims.get("alg_none"):
        token = unsigned(base)
    else:
        token = sign(base, key=OTHER_KEY if claims.get("signed_by_another_key") else None)

    def provider(request):
        if request.url.path.endswith("/certs"):
            return httpx.Response(200, json=jwks())
        return httpx.Response(200, json={"access_token": token, "expires_in": 300})

    settings = make_settings(
        keycloak_url="http://keycloak/auth",
        keycloak_service_client_id="xana-events",
        keycloak_service_client_secret="service-client-secret",
    )
    identity = ServiceIdentity(settings, transport=httpx.MockTransport(provider))
    assert await identity.renew() is None
    assert identity.token() is None and identity.claims() == {}
    assert "failed a check" in identity.problem
    await identity.close()


async def test_a_service_token_that_fails_later_replaces_the_good_one_with_none():
    issuer = "http://keycloak/auth/realms/iff"
    answers = [sign(claims_for(issuer, "Bearer", "xana-events")), sign(claims_for(issuer, "Bearer", "other"))]

    def provider(request):
        if request.url.path.endswith("/certs"):
            return httpx.Response(200, json=jwks())
        return httpx.Response(200, json={"access_token": answers.pop(0), "expires_in": 300})

    settings = make_settings(
        keycloak_url="http://keycloak/auth",
        keycloak_service_client_id="xana-events",
        keycloak_service_client_secret="service-client-secret",
    )
    identity = ServiceIdentity(settings, transport=httpx.MockTransport(provider))
    assert await identity.renew() == 300 and identity.token()
    assert await identity.renew() is None and identity.token() is None
    await identity.close()


async def test_service_keys_unreachable_count_as_a_failure():
    def provider(request):
        if request.url.path.endswith("/certs"):
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"access_token": sign(claims_for("x", "Bearer", "y")), "expires_in": 300})

    settings = make_settings(
        keycloak_url="http://keycloak/auth",
        keycloak_service_client_id="xana-events",
        keycloak_service_client_secret="service-client-secret",
    )
    identity = ServiceIdentity(settings, transport=httpx.MockTransport(provider))
    assert await identity.renew() is None and identity.token() is None
    assert "keys could not be fetched" in identity.problem
    await identity.close()


# The operator's tokens at the sign-in and the refresh ------------------------------------------------------------


@pytest.mark.parametrize(
    "how",
    [
        {"key": OTHER_KEY},
        {"algorithm": "RS512"},
        {"algorithm": "PS256"},
        {"kid": "unknown"},
    ],
)
async def test_tokens_from_the_exchange_that_fail_end_the_sign_in_as_failed(how):
    from app.auth import SignInFailed

    realm = Realm()
    realm.sign_with = how
    s = store(realm)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "alice")
    assert refused.value.kind == "failed" and s.count == 0
    await s.close()


@pytest.mark.parametrize(
    "claims", [{"typ": "ID"}, {"azp": "scorpio"}, {"iss": "https://evil.example/realms/iff"}, {"exp": 1}]
)
async def test_an_access_token_from_the_exchange_that_fails_ends_the_sign_in(claims):
    from app.auth import SignInFailed

    realm = Realm()
    realm.access_token_claims = claims
    s = store(realm)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "alice")
    assert refused.value.kind == "failed" and s.count == 0
    await s.close()


async def test_a_refreshed_token_that_fails_ends_the_session_at_once():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    await bob._stop_refresh()  # only alice's refresh runs here
    realm.sign_with = {"key": OTHER_KEY}
    assert await alice._refresh() == "rejected"
    first = alice.token()
    assert first is not None  # the failing token was never taken
    from tests.session_support import until

    alice._start()
    await until(lambda: alice.ended)
    assert s.resolve(alice.id) is None and s.resolve(bob.id) is bob
    await s.close()


async def test_the_refresh_stores_the_rotated_refresh_token_and_never_sends_the_old_one_again():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    await alice._stop_refresh()
    first = alice._tokens.refresh
    assert await alice._refresh() == "granted"
    second = alice._tokens.refresh
    assert second != first
    assert await alice._refresh() == "granted"
    sent = [form["refresh_token"] for _, form in realm.calls if form.get("grant_type") == "refresh_token"]
    assert sent == [first, second]
    await s.close()


async def test_a_refresh_with_keys_unreachable_is_tried_again():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    await alice._stop_refresh()
    alice._store.verifier.keys._keys = {}  # as if none were known
    alice._store.verifier.keys._tried_at = s.clock()
    assert await alice._refresh() == "unreachable"
    assert not alice.ended and alice.token()
    await s.close()


@pytest.mark.parametrize("status", [500, 502, 503])
async def test_a_5xx_at_the_refresh_is_tried_again(status):
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    await alice._stop_refresh()
    realm.refresh_answer = httpx.Response(status)
    assert await alice._refresh() == "unreachable"
    realm.refresh_answer = None
    assert await alice._refresh() == "granted"
    await s.close()
