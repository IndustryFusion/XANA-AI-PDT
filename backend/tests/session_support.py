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
"""A fake identity provider with several operators, speaking the authorization code flow, and helpers to sign them
in, on the session store or through the API, as a browser would."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

from app.auth import KeycloakSession, pkce_challenge
from tests.conftest import OPERATOR_SECRET, make_settings
from tests.token_support import jwks, sign

URL = "http://keycloak.test/auth"
HEADER = {"X-XANA-Request": "1"}
OPERATOR_CLIENT = "xana-operator"

ADMIN = {"resource_access": {"scorpio": {"roles": ["Factory-Admin"]}}, "realm_access": {"roles": ["kms-admin"]}}
READER = {"resource_access": {"scorpio": {"roles": ["Factory-Reader"]}}}
NOBODY: dict[str, Any] = {}


def jwt(**claims: Any) -> str:
    """A token signed with the realm's published key, valid for five minutes from now unless the claims say
    otherwise."""
    now = int(time.time())
    return sign({"iat": now, "exp": now + 300, **claims})


def unverified(token: str) -> dict[str, Any]:
    """A token's claims, for a test to look at; the backend never reads a token this way."""
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def query(address: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(address).query))


def make_code(user: str, nonce: str, challenge: str, **extra: Any) -> str:
    """The code the fake provider gives after `user` signed in on its page: it says who, for which sign-in."""
    body = {"user": user, "nonce": nonce, "challenge": challenge, **extra}
    return base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")


def read_code(code: str) -> dict[str, Any] | None:
    try:
        body = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def form_of(request: httpx.Request) -> dict[str, str]:
    return dict(parse_qsl(request.content.decode(), keep_blank_values=True))


def issuer_of(request: httpx.Request) -> str:
    """The realm's issuer as the provider names it: the address it was asked at."""
    path = request.url.path.split("/protocol/")[0]
    return f"{request.url.scheme}://{request.url.netloc.decode()}{path}"


def check_code(request: httpx.Request, form: dict[str, str], used: set[str]) -> tuple[httpx.Response | None, dict]:
    """The checks of a code grant, as Keycloak makes them: the client and its secret, a code not used before, the
    redirect address, and the PKCE verifier against the challenge. An error answer, or the code's content."""
    if form.get("client_id") != OPERATOR_CLIENT or form.get("client_secret") != OPERATOR_SECRET:
        return httpx.Response(401, json={"error": "unauthorized_client", "error_description": "Invalid client"}), {}
    code = form.get("code", "")
    content = read_code(code)
    if content is None or code in used:
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Code not valid"}), {}
    used.add(code)
    if not form.get("redirect_uri", "").endswith("/api/auth/callback"):
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Incorrect redirect_uri"}), {}
    if pkce_challenge(form.get("code_verifier", "")) != content.get("challenge"):
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE verification failed"}), {}
    return None, content


class Realm:
    """Operators by name, each with their own claims. Tokens are numbered and say whose they are; a refresh token
    stands for its operator. A code says who signed in on the provider's page, for which sign-in."""

    def __init__(self, expires_in: int = 300, **operators: dict[str, Any]) -> None:
        self.expires_in = expires_in
        self.operators = operators or {"alice": ADMIN, "bob": READER}
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.issued = 0
        self.owners: dict[str, str] = {}
        self.failing: set[str] = set()  # operators whose refreshes fail
        self.used_codes: set[str] = set()
        self.down = False
        self.id_token_claims: dict[str, Any] = {}  # added to (or replacing in) every ID token
        self.access_token_claims: dict[str, Any] = {}  # added to (or replacing in) every access token
        self.keys = jwks()  # the published keys
        self.keys_down = False
        self.key_fetches = 0
        self.refresh_answer: httpx.Response | None = None  # a refresh's answer instead of new tokens
        self.sign_with: dict[str, Any] = {}  # how tokens are signed: `sign`'s key, kid, algorithm

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/certs"):
            self.key_fetches += 1
            if self.keys_down or self.down:
                raise httpx.ConnectError("refused")
            return httpx.Response(200, json=self.keys)
        form = form_of(request)
        self.calls.append((request.url.path, form))
        if self.down:
            raise httpx.ConnectError("refused")
        if request.url.path.endswith("/logout"):
            return httpx.Response(204)
        nonce = None
        if form.get("grant_type") == "authorization_code":
            refused, content = check_code(request, form, self.used_codes)
            if refused is not None:
                return refused
            user, nonce = content["user"], content["nonce"]
            if user not in self.operators:
                return httpx.Response(400, json={"error": "invalid_grant"})
        else:
            if self.refresh_answer is not None:
                return self.refresh_answer
            user = self.owners.get(form.get("refresh_token", ""), "")
            if not user or user in self.failing:
                return httpx.Response(400, json={"error": "invalid_grant"})
        self.issued += 1
        refresh = f"refresh-{user}-{self.issued}"
        self.owners[refresh] = user
        now = int(time.time())
        times = {"iat": now, "exp": now + self.expires_in}
        claims = {
            "iss": issuer_of(request),
            "typ": "Bearer",
            "azp": OPERATOR_CLIENT,
            "sub": f"id-{user}",
            "preferred_username": user,
            "n": self.issued,
            **times,
            **self.operators[user],
            **self.access_token_claims,
        }
        id_claims = {
            "iss": issuer_of(request),
            "typ": "ID",
            "aud": OPERATOR_CLIENT,
            "azp": OPERATOR_CLIENT,
            "sub": f"id-{user}",
            "nonce": nonce,
            "n": self.issued,
            **times,
            **self.id_token_claims,
        }
        if nonce is None:
            del id_claims["nonce"]
        return httpx.Response(
            200,
            json={
                "access_token": sign(claims, **self.sign_with),
                "refresh_token": refresh,
                "id_token": sign(id_claims, **self.sign_with),
                "expires_in": self.expires_in,
            },
        )

    def ended(self) -> list[str]:
        """The refresh tokens the provider was told to end, in order."""
        return [form["refresh_token"] for path, form in self.calls if path.endswith("/logout")]

    def refreshes(self, user: str | None = None) -> int:
        return sum(
            form.get("grant_type") == "refresh_token"
            and (user is None or self.owners.get(form["refresh_token"]) == user)
            for _, form in self.calls
        )


def store(realm: Any, retry_s: float = 0.01, **settings: Any) -> KeycloakSession:
    configured = make_settings(**{"keycloak_url": URL, "keycloak_client_id": "scorpio", **settings})
    return KeycloakSession(configured, transport=httpx.MockTransport(realm), retry_s=retry_s)


async def sign_in(sessions: KeycloakSession, user: str = "alice", replacing: str | None = None, **code: Any):
    """Signs `user` in on the store as the browser and the provider would: start, the provider's page, return."""
    key, address = sessions.begin_sign_in(None, replacing=replacing)
    given = query(address)
    # `code` may give another nonce or challenge than the sign-in's, as a forged or mixed-up return would.
    nonce, challenge = code.pop("nonce", given["nonce"]), code.pop("challenge", given["code_challenge"])
    returned = make_code(user, nonce, challenge, **code)
    session, _ = await sessions.complete_sign_in(key, given["state"], returned)
    return session


def start_sign_in(client: Any, return_to: str | None = None, headers: dict | None = None) -> dict[str, str]:
    """Starts a sign-in through the API: the parameters the browser carries to the provider's page."""
    params = {"return_to": return_to} if return_to is not None else {}
    answer = client.get("/api/auth/login", params=params, headers=headers, follow_redirects=False)
    assert answer.status_code == 302, answer.text
    return query(answer.headers["location"])


def api_sign_in(
    client: Any, user: str = "alice", return_to: str | None = None, headers: dict | None = None
) -> httpx.Response:
    """Signs `user` in through the API as a browser would; the answer of the return, which sets the cookie."""
    given = start_sign_in(client, return_to, headers)
    code = make_code(user, given["nonce"], given["code_challenge"])
    return client.get(
        "/api/auth/callback",
        params={"code": code, "state": given["state"]},
        headers=headers,
        follow_redirects=False,
    )


def signed_in(client: Any, user: str = "alice") -> dict[str, Any]:
    """Signs in through the API and answers the session status."""
    answer = api_sign_in(client, user)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return client.get("/api/auth/status").json()


async def until(check: Any, within: float = 3) -> None:
    deadline = asyncio.get_running_loop().time() + within
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


async def api_sign_in_async(client: httpx.AsyncClient, user: str = "alice") -> httpx.Response:
    """`api_sign_in` for an asynchronous client of the app."""
    start = await client.get("/api/auth/login", follow_redirects=False)
    assert start.status_code == 302, start.text
    given = query(start.headers["location"])
    code = make_code(user, given["nonce"], given["code_challenge"])
    return await client.get(
        "/api/auth/callback", params={"code": code, "state": given["state"]}, follow_redirects=False
    )
