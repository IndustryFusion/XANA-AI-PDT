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
"""The operator's session with the identity provider.

One session per backend process, held in memory only. See `gh-21-keycloak-sign-in`'s
design for why, and what it means.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, NoReturn

import httpx

from app.config import Settings
from app.errors import conflict, unauthorized, unavailable

log = logging.getLogger(__name__)

REFRESH_MARGIN_S = 60
# Five tries, this far apart, last for most of the margin, so that a provider restart doesn't end a session.
REFRESH_RETRY_S = 12
PROVIDER_TIMEOUT_S = 10
MAX_REFRESH_FAILURES = 5
PROVIDER = "Keycloak"

SignInHook = Callable[[], Awaitable[None]]


# The roles that may read, and the one that may change, the factory's data: the context broker's check, which takes
# them on the platform's client or as realm roles. The broker knows no writer role.
READ_ROLES = ("Factory-Admin", "Factory-Reader")
WRITE_ROLE = "Factory-Admin"


@dataclass
class _Tokens:
    access: str
    refresh: str | None
    expires_at: float


def token_claims(token: str) -> dict[str, Any]:
    """The claims of a JWT, without verifying its signature: only for a token this backend received
    from the identity provider over its own connection, never one a caller sent. They are shown, and
    decide who may change the allowed contexts."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError, binascii.Error):
        return {}
    return claims if isinstance(claims, dict) else {}


def _refuse_sign_in(response: httpx.Response) -> NoReturn:
    """Tells wrong credentials from a provider refusing this client, which a new password can't fix."""
    try:
        code = response.json().get("error")
    except (ValueError, AttributeError):
        code = None
    if code == "invalid_grant" or (code is None and response.status_code == 401):
        raise unauthorized("The username or password is not correct.")
    known = code if isinstance(code, str) and code.replace("_", "").isalpha() else f"HTTP {response.status_code}"
    raise unavailable(f"The identity provider refused the sign-in: {known}.")


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


class KeycloakSession:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        retry_s: float = REFRESH_RETRY_S,
    ) -> None:
        self._s = settings
        self._transport = transport
        self._clock = clock
        self._retry_s = retry_s
        self._tokens: _Tokens | None = None
        self._task: asyncio.Task[None] | None = None
        self._changing = asyncio.Lock()  # sign-in, sign-out and refresh change the session one at a time
        self.on_sign_in: list[SignInHook] = []

    @property
    def enabled(self) -> bool:
        return bool(self._s.keycloak_url)

    def token(self) -> str | None:
        """The current access token, or None when nobody is signed in or it has run out."""
        if self._tokens is None or self._tokens.expires_at <= self._clock():
            return None
        return self._tokens.access

    def config(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "provider": PROVIDER}

    @property
    def client_id(self) -> str:
        return self._s.keycloak_client_id

    def client_roles(self) -> list[str]:
        """The signed-in operator's roles on the platform's client, from a token this session asked for
        itself; none when nobody is signed in."""
        token = self.token()
        if token is None:
            return []
        access = token_claims(token).get("resource_access")
        client = access.get(self.client_id) if isinstance(access, dict) else None
        roles = client.get("roles") if isinstance(client, dict) else None
        return [role for role in roles if isinstance(role, str)] if isinstance(roles, list) else []

    def data_roles(self) -> list[str]:
        """The operator's roles that the broker checks: on the platform's client and in the realm."""
        token = self.token()
        if token is None:
            return []
        access = token_claims(token).get("realm_access")
        roles = access.get("roles") if isinstance(access, dict) else None
        realm = [role for role in roles if isinstance(role, str)] if isinstance(roles, list) else []
        return [*self.client_roles(), *realm]

    def may_write_data(self) -> bool:
        """Whether the signed-in operator may change the factory's data."""
        return WRITE_ROLE in self.data_roles()

    def write_role(self) -> str:
        """The role that may change the factory's data, as operators read it."""
        return f"{WRITE_ROLE} on client {self.client_id}"

    def data_rights(self) -> dict[str, Any] | None:
        """What the signed-in operator may do with the factory's data, and the roles that may; None when nobody is
        signed in."""
        token = self.token()
        if token is None:
            return None
        claims = token_claims(token)
        return {
            # Who it is, so that the health report never gives one operator another's access.
            "operator": str(claims.get("sub") or claims.get("preferred_username", "")),
            "read": any(role in READ_ROLES for role in self.data_roles()),
            "write": self.may_write_data(),
            "read_role": self.read_role(),
            "write_role": self.write_role(),
        }

    def status(self) -> dict[str, Any]:
        token = self.token()
        if token is None:
            return {
                "valid": False,
                "user": None,
                "factory_id": None,
                "company_id": None,
                "token_expires_in_s": None,
                "may_read_data": None,
                "read_role": self.read_role(),
                "may_write_data": None,
                "write_role": self.write_role(),
            }
        claims = token_claims(token)
        return {
            "valid": True,
            "user": {
                "username": str(claims.get("preferred_username", "")),
                "name": str(claims.get("name") or claims.get("preferred_username", "")),
                "email": str(claims.get("email", "")),
            },
            "factory_id": _text(claims.get("ifric_factory_id")) or self._s.factory_id,
            "company_id": _text(claims.get("ifric_company_id")),
            "token_expires_in_s": max(0, round(self._tokens.expires_at - self._clock())),
            # Whether the operator may read the factory's data: the broker refuses everyone else.
            "may_read_data": any(role in READ_ROLES for role in self.data_roles()),
            "read_role": self.read_role(),
            "may_write_data": self.may_write_data(),
            "write_role": self.write_role(),
        }

    def read_role(self) -> str:
        """The roles that may read the factory's data, as operators read them."""
        return f"{' or '.join(READ_ROLES)} on client {self.client_id}"

    async def connect(self, username: str, password: str) -> dict[str, Any]:
        if not self.enabled:
            raise conflict("Sign-in is not enabled on this backend.")
        grant = {"grant_type": "password", "username": username, "password": password}
        async with self._changing:
            try:
                response = await self._post("token", grant)
            except httpx.HTTPError:
                raise unavailable("The identity provider could not be reached.") from None
            if response.status_code in (400, 401):
                _refuse_sign_in(response)
            if response.status_code != 200:
                raise unavailable(f"The identity provider answered HTTP {response.status_code}.")
            try:
                tokens = self._tokens_from(response)
            except ValueError:
                raise unavailable("The identity provider sent an unexpected answer.") from None
            replaced = self._tokens
            await self._stop_refresh()
            self._tokens = tokens
            self._task = asyncio.create_task(self._keep_fresh())
            await self._end_at_provider(replaced)
        await self._run_hooks()
        return self.status()

    async def logout(self) -> None:
        async with self._changing:
            tokens, self._tokens = self._tokens, None
            await self._stop_refresh()
            await self._end_at_provider(tokens)

    async def close(self) -> None:
        await self._stop_refresh()

    # Internals -------------------------------------------------------------

    async def _post(self, endpoint: str, form: dict[str, str]) -> httpx.Response:
        s = self._s
        url = f"{s.keycloak_url.rstrip('/')}/realms/{s.keycloak_realm}/protocol/openid-connect/{endpoint}"
        async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT_S, transport=self._transport) as client:
            return await client.post(url, data={"client_id": s.keycloak_client_id, **form})

    def _tokens_from(self, response: httpx.Response) -> _Tokens:
        """The tokens in a provider's answer. Anything unexpected raises a ValueError, naming no value."""
        answer = response.json()
        if not isinstance(answer, dict):
            raise ValueError("not an object")
        access, refresh, expires_in = answer.get("access_token"), answer.get("refresh_token"), answer.get("expires_in")
        if not access or not isinstance(access, str):
            raise ValueError("no access token")
        if refresh is not None and not isinstance(refresh, str):
            raise ValueError("unusable refresh token")
        if isinstance(expires_in, bool) or not isinstance(expires_in, int | float) or expires_in <= 0:
            raise ValueError("unusable expiry")
        return _Tokens(access, refresh, self._clock() + expires_in)

    async def _end_at_provider(self, tokens: _Tokens | None) -> None:
        """Tells the provider a session is over, if it can be told. The session has ended here either way."""
        if tokens is None or not tokens.refresh:
            return
        try:
            response = await self._post("logout", {"refresh_token": tokens.refresh})
            if response.status_code >= 400:
                log.warning("The identity provider refused to end a session: HTTP %d.", response.status_code)
        except httpx.HTTPError as error:
            log.warning("The identity provider was not told about the sign-out (%s).", type(error).__name__)

    async def _stop_refresh(self) -> None:
        task, self._task = self._task, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.wait({task})

    async def _keep_fresh(self) -> None:
        failures = 0
        while self._tokens is not None:
            await asyncio.sleep(
                max(1.0, self._tokens.expires_at - self._clock() - REFRESH_MARGIN_S) if not failures else self._retry_s
            )
            if await self._refresh():
                failures = 0
                continue
            failures += 1
            if failures >= MAX_REFRESH_FAILURES:
                log.warning("The session ended: %d token refreshes failed in a row.", failures)
                self._tokens = None

    async def _refresh(self) -> bool:
        async with self._changing:
            if self._tokens is None:
                return True  # signed out in the meantime
            try:
                response = await self._post(
                    "token", {"grant_type": "refresh_token", "refresh_token": self._tokens.refresh or ""}
                )
                if response.status_code == 200:
                    self._tokens = self._tokens_from(response)
                    return True
                log.warning("Token refresh failed: HTTP %d.", response.status_code)
            except Exception as error:  # noqa: BLE001 - any failure counts towards ending the session
                log.warning("Token refresh failed: %s.", type(error).__name__)
            return False

    async def _run_hooks(self) -> None:
        for hook in self.on_sign_in:
            try:
                await hook()
            except Exception:
                log.exception("A step after sign-in failed")
