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
"""Signing in at a real Keycloak as a browser does, for the tests against the local environment's Keycloak and as
the way a script signs in to XANA: follow XANA's redirect to Keycloak's sign-in page, post its form (and a new
password when Keycloak asks for one), and hand the code Keycloak sends back to XANA's return address.

The operator client `xana-operator` of the development realm accepts the return addresses under
`http://localhost:8000`, so the backend's settings use `PUBLIC_URL=http://localhost:8000`.
"""

from __future__ import annotations

import html
import os
import re
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit

import httpx

# The development realm's operator client (backend/keycloak/realm-iff.json) and the address its return goes to.
OPERATOR_CLIENT = {
    "keycloak_operator_client_id": "xana-operator",
    "keycloak_operator_client_secret": os.environ.get(
        "TEST_OPERATOR_CLIENT_SECRET", "local-development-only-operator-secret"
    ),
    "public_url": "http://localhost:8000",
}

FORM_ACTION = re.compile(r'<form[^>]*\baction="([^"]+)"', re.IGNORECASE)


def _form_action(page: httpx.Response) -> str:
    match = FORM_ACTION.search(page.text)
    assert match, f"no form on Keycloak's page (HTTP {page.status_code})"
    return urljoin(str(page.url), html.unescape(match.group(1)))


def _keep_cookies(jar: dict[str, str], answer: httpx.Response) -> None:
    """Keeps the cookies an answer sets. Keycloak marks its cookies Secure, which a browser sends to http://localhost
    as well, but httpx's cookie jar doesn't; so they are kept by hand."""
    for line in answer.headers.get_list("set-cookie"):
        name, _, value = line.split(";", 1)[0].partition("=")
        jar[name.strip()] = value


def _cookie_header(jar: dict[str, str]) -> dict[str, str]:
    return {"Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())} if jar else {}


def keycloak_code(
    authorize: str,
    username: str,
    password: str,
    new_password: str | None = None,
    jar: dict[str, str] | None = None,
) -> dict[str, str]:
    """Signs in on Keycloak's page that `authorize` opens, and answers the parameters of the return (code, state, or
    error). With `new_password`, answers Keycloak's request to set one (a temporary password).

    Like a browser, it follows Keycloak's own redirects after the form: Keycloak 25 answers a sign-in with a required
    action (a temporary password) with a redirect to its required-action page, which then shows the new-password form.
    Only a redirect away from Keycloak is the return. `jar` keeps Keycloak's cookies between sign-ins, as one browser
    does: Keycloak then answers the next sign-in from its own session, without its page."""
    keycloak = urlsplit(authorize).netloc
    jar = {} if jar is None else jar
    with httpx.Client(follow_redirects=False, timeout=20) as browser:
        address = authorize
        for _ in range(5):
            page = browser.get(address, headers=_cookie_header(jar))
            _keep_cookies(jar, page)
            if not page.is_redirect:
                break
            address = urljoin(address, page.headers["location"])
            if urlsplit(address).netloc != keycloak:
                return dict(parse_qsl(urlsplit(address).query))
        answer = browser.post(
            _form_action(page), data={"username": username, "password": password}, headers=_cookie_header(jar)
        )
        _keep_cookies(jar, answer)
        for _ in range(6):
            if answer.is_redirect:
                target = urljoin(str(answer.url), answer.headers["location"])
                if urlsplit(target).netloc != keycloak:
                    return dict(parse_qsl(urlsplit(target).query))
                answer = browser.get(target, headers=_cookie_header(jar))
                _keep_cookies(jar, answer)
                continue
            if answer.status_code == 200 and new_password is not None and "password-new" in answer.text:
                answer = browser.post(
                    _form_action(answer),
                    data={"password-new": new_password, "password-confirm": new_password},
                    headers=_cookie_header(jar),
                )
                _keep_cookies(jar, answer)
                new_password = None
                continue
            break
        raise AssertionError(f"Keycloak did not sign in (HTTP {answer.status_code})")


async def store_sign_in(
    sessions: Any, username: str, password: str, jar: dict[str, str] | None = None, replacing: str | None = None
) -> Any:
    """Signs in on a session store through Keycloak's page: the new operator session. `jar` and `replacing` are the
    browser's Keycloak cookies and the session it holds, for signing in again in one browser."""
    key, authorize = sessions.begin_sign_in(None, replacing=replacing)
    returned = keycloak_code(authorize, username, password, jar=jar)
    session, _ = await sessions.complete_sign_in(
        key, returned.get("state"), returned.get("code"), returned.get("error")
    )
    return session


def api_sign_in(client: Any, username: str, password: str, new_password: str | None = None) -> httpx.Response:
    """Signs in through XANA's API (a TestClient or an httpx client of XANA) and Keycloak's page; the answer of
    XANA's return address, which sets the session cookie."""
    start = client.get("/api/auth/login", follow_redirects=False)
    assert start.status_code == 302, start.text
    returned = keycloak_code(start.headers["location"], username, password, new_password)
    return client.get("/api/auth/callback", params=returned, follow_redirects=False)
