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
"""Signed tokens as the identity provider makes them, and its published keys: RSA keys made here, tokens signed with
PyJWT. `sign` makes an RS256 token by default; any header, algorithm or key can be given, to forge one."""

from __future__ import annotations

import json
import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

KID = "test-key-1"


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY = new_key()
OTHER_KEY = new_key()


def public_jwk(key: rsa.RSAPrivateKey, kid: str = KID, **extra: Any) -> dict[str, Any]:
    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    return {**jwk, "kid": kid, "use": "sig", "alg": "RS256", **extra}


def jwks(*keys: tuple[rsa.RSAPrivateKey, str]) -> dict[str, Any]:
    """The realm's published keys, as `/protocol/openid-connect/certs` answers them: the given signing keys, and an
    encryption key, which Keycloak publishes too and which must never verify a signature."""
    published = [public_jwk(key, kid) for key, kid in (keys or ((KEY, KID),))]
    published.append(public_jwk(OTHER_KEY, "enc-key", use="enc", alg="RSA-OAEP"))
    return {"keys": published}


def sign(
    claims: dict[str, Any],
    key: Any = None,
    kid: str | None = KID,
    algorithm: str = "RS256",
    headers: dict[str, Any] | None = None,
) -> str:
    header = {**({"kid": kid} if kid is not None else {}), **(headers or {})}
    return jwt.encode(claims, key if key is not None else KEY, algorithm=algorithm, headers=header)


def claims_for(
    issuer: str,
    typ: str,
    azp: str,
    lifetime: int = 300,
    now: float | None = None,
    **claims: Any,
) -> dict[str, Any]:
    issued = int(now if now is not None else time.time())
    return {"iss": issuer, "typ": typ, "azp": azp, "iat": issued, "exp": issued + lifetime, **claims}


def unsigned(claims: dict[str, Any]) -> str:
    """A token with `alg` `none` and no signature."""
    return jwt.encode(claims, None, algorithm="none", headers={"kid": KID})
