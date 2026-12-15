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
"""A fake Keycloak admin API for user management: one realm, its users, clients, roles and role mappings, the
client-credentials grant of the user management client, and every request it received.

Its error bodies carry `KEYCLOAK_BODY`, so tests can show that no answer, log line or record repeats them.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any
from urllib.parse import parse_qsl

import httpx

URL = "http://keycloak.test/auth"
REALM = "iff"
ADMIN_CLIENT = "xana-user-admin"
ADMIN_SECRET = "xana-user-admin-very-s3cret"
KEYCLOAK_BODY = "keycloak-internal-detail-7f3a"
ADMIN = f"/auth/admin/realms/{REALM}"
TOKEN = f"/auth/realms/{REALM}/protocol/openid-connect/token"

REALM_MANAGEMENT_ROLES = [
    "realm-admin",
    "manage-users",
    "view-users",
    "query-users",
    "view-clients",
    "view-realm",
    "manage-realm",
    "manage-clients",
]


def _id() -> str:
    return str(uuid.uuid4())


class AdminRealm:
    """The realm as the user management client sees it, whose service account holds only `realm-management`
    `manage-users`: it reads users and their role mappings, lists the roles a user may still be given (realm roles,
    and client roles through the admin console's search) and maps them, but reading the realm's roles or clients is
    refused with 403, as Keycloak refuses it without `view-realm` and `view-clients`. `accept_any_mapping` makes it
    map any role, even one it doesn't know (as `manage-users` would for the roles the client holds): only XANA's
    allowlist stands then."""

    def __init__(self, realm_roles: tuple[str, ...] = ("Tenant-Admin", "kms-admin", "default-roles-iff")) -> None:
        self.realm_roles: dict[str, dict[str, Any]] = {}
        for name in realm_roles:
            self.add_realm_role(name)
        self.composites: dict[str, set[str]] = {}  # realm role -> the realm roles it contains
        self.clients: dict[str, dict[str, Any]] = {}
        self.client_roles: dict[str, dict[str, dict[str, Any]]] = {}
        self.add_client("scorpio", "Factory-Admin", "Factory-Reader", "Factory-Writer", "Subscriber")
        self.add_client("fuseki", "Factory-Admin", "Factory-Reader")
        self.add_client("alerta", "admin")
        self.add_client("realm-management", *REALM_MANAGEMENT_ROLES)
        self.add_client(ADMIN_CLIENT)
        self.users: dict[str, dict[str, Any]] = {}
        self.realm_mappings: dict[str, set[str]] = {}
        self.client_mappings: dict[str, dict[str, set[str]]] = {}
        # The roles a user holds through a group: (client ID, name), the client None for a realm role.
        self.group_roles: dict[str, set[tuple[str | None, str]]] = {}
        self.passwords: dict[str, tuple[str, bool]] = {}
        self.logged_out: list[str] = []
        self.requests: list[tuple[str, str, Any]] = []
        self.issued = 0
        self.valid_tokens: set[str] = set()
        self.expires_in = 300
        self.down = False
        self.accept_any_mapping = False
        # (method, path pattern relative to the admin root) -> status; the first match answers with its status.
        self.failures: list[tuple[str, str, int]] = []
        self.fail_after_change: str | None = None  # GETs of these paths fail once a role mapping was changed
        self.create_status: tuple[int, dict[str, Any]] | None = None
        self.add_service_account(ADMIN_CLIENT)

    # Building the realm -----------------------------------------------------------------------------

    def add_realm_role(self, name: str) -> None:
        self.realm_roles[name] = {"id": f"realm-{name}", "name": name, "composite": False, "clientRole": False}

    def add_client(self, client_id: str, *roles: str) -> str:
        cid = f"uuid-{client_id}"
        self.clients[client_id] = {"id": cid, "clientId": client_id}
        self.client_roles[client_id] = {
            r: {"id": f"{client_id}-{r}", "name": r, "clientRole": True, "containerId": cid} for r in roles
        }
        return cid

    def add_user(
        self,
        username: str,
        *,
        realm: tuple[str, ...] = (),
        clients: dict[str, tuple[str, ...]] | None = None,
        enabled: bool = True,
        required: tuple[str, ...] = (),
        first: str | None = None,
        last: str | None = None,
        email: str | None = None,
        user_id: str | None = None,
    ) -> str:
        uid = user_id or _id()
        self.users[uid] = {
            "id": uid,
            "username": username,
            "firstName": first if first is not None else username.capitalize(),
            "lastName": last if last is not None else "Smith" if "smith" in username else "Doe",
            "email": email if email is not None else f"{username}@example.org",
            "enabled": enabled,
            "requiredActions": list(required),
            "emailVerified": False,
        }
        self.realm_mappings[uid] = set(realm)
        self.client_mappings[uid] = {c: set(r) for c, r in (clients or {}).items()}
        return uid

    def add_service_account(self, client_id: str) -> str:
        uid = self.add_user(f"service-account-{client_id}", clients={"realm-management": ("manage-users",)})
        self.users[uid]["serviceAccountClientId"] = client_id
        return uid

    def by_name(self, username: str) -> str:
        return next(uid for uid, u in self.users.items() if u["username"] == username)

    def held(self, uid: str) -> set[tuple[str | None, str]]:
        """Direct mappings as (client or None, role)."""
        held = {(None, r) for r in self.realm_mappings.get(uid, set())}
        for client, roles in self.client_mappings.get(uid, {}).items():
            held |= {(client, r) for r in roles}
        return held

    def fail(self, method: str, pattern: str, status: int) -> None:
        self.failures.append((method, pattern, status))

    def mapping_requests(self) -> list[tuple[str, str, Any]]:
        return [r for r in self.requests if "/role-mappings" in r[1] and r[0] in ("POST", "DELETE")]

    def admin_requests(self) -> list[tuple[str, str, Any]]:
        """Every request but the token grant."""
        return [r for r in self.requests if r[1] != TOKEN]

    # Answering ----------------------------------------------------------------------------------------

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body: Any = None
        if request.content:
            text = request.content.decode()
            try:
                body = json.loads(text)
            except ValueError:
                body = dict(parse_qsl(text))
        self.requests.append((request.method, request.url.path, body))
        if self.down:
            raise httpx.ConnectError("connection refused")
        if request.url.path == TOKEN:
            return self._token(body or {})
        if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.valid_tokens:
            return httpx.Response(401, json={"error": "HTTP 401 Unauthorized", "detail": KEYCLOAK_BODY})
        path = request.url.path.removeprefix(ADMIN)
        for method, pattern, status in self.failures:
            if method == request.method and re.fullmatch(pattern, path):
                return httpx.Response(status, json={"errorMessage": KEYCLOAK_BODY})
        late = self.fail_after_change
        if late and request.method == "GET" and re.fullmatch(late, path) and self.mapping_requests():
            return httpx.Response(500, json={"errorMessage": KEYCLOAK_BODY})
        return self._admin(request.method, path, dict(request.url.params), body)

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if form.get("grant_type") != "client_credentials":
            return httpx.Response(400, json={"error": "unsupported_grant_type", "detail": KEYCLOAK_BODY})
        if form.get("client_id") != ADMIN_CLIENT or form.get("client_secret") != ADMIN_SECRET:
            return httpx.Response(401, json={"error": "unauthorized_client", "detail": KEYCLOAK_BODY})
        self.issued += 1
        token = f"admin-access-token-{self.issued}"
        self.valid_tokens.add(token)
        return httpx.Response(200, json={"access_token": token, "expires_in": self.expires_in})

    def _admin(self, method: str, path: str, params: dict[str, str], body: Any) -> httpx.Response:  # noqa: C901, PLR0911, PLR0912
        parts = path.strip("/").split("/")
        if parts == ["users"] and method == "GET":
            return httpx.Response(200, json=self._list(params))
        if parts == ["users"] and method == "POST":
            return self._create(body)
        if parts[0] in ("clients", "roles"):
            # Without view-clients and view-realm.
            return httpx.Response(403, json={"error": "unknown_error", "detail": KEYCLOAK_BODY})
        if parts[:3] == ["ui-ext", "available-roles", "users"] and len(parts) == 4 and method == "GET":
            if parts[3] not in self.users:
                return self._missing("User not found")
            return httpx.Response(200, json=self._available_client_roles(parts[3], params))
        if parts[:3] == ["ui-ext", "effective-roles", "users"] and len(parts) == 4 and method == "GET":
            if parts[3] not in self.users:
                return self._missing("User not found")
            first, most = int(params.get("first", 0)), int(params.get("max", 10))
            return httpx.Response(200, json=self._effective_client_roles(parts[3])[first : first + most])
        if parts[0] != "users" or len(parts) < 2:
            return self._missing("unknown path")
        uid = parts[1]
        user = self.users.get(uid)
        if user is None:
            return self._missing("User not found")
        rest = parts[2:]
        if not rest:
            if method == "GET":
                return httpx.Response(200, json=user)
            if method == "PUT":
                user.update({k: v for k, v in body.items() if k in ("enabled", "requiredActions", "firstName")})
                return httpx.Response(204)
            if method == "DELETE":
                del self.users[uid]
                return httpx.Response(204)
        if rest == ["reset-password"] and method == "PUT":
            self.passwords[uid] = (body["value"], bool(body.get("temporary")))
            if body.get("temporary") and "UPDATE_PASSWORD" not in user["requiredActions"]:
                user["requiredActions"].append("UPDATE_PASSWORD")
            return httpx.Response(204)
        if rest == ["logout"] and method == "POST":
            self.logged_out.append(uid)
            return httpx.Response(204)
        if rest == ["role-mappings"] and method == "GET":
            return httpx.Response(200, json=self._mappings(uid))
        if rest == ["role-mappings", "realm", "available"] and method == "GET":
            held = self.realm_mappings[uid]
            return httpx.Response(200, json=[rep for name, rep in self.realm_roles.items() if name not in held])
        if rest == ["role-mappings", "realm", "composite"] and method == "GET":
            return httpx.Response(
                200, json=[self.realm_roles[r] for r in self._effective(uid) if r in self.realm_roles]
            )
        if rest == ["role-mappings", "realm"] and method in ("POST", "DELETE"):
            return self._map(uid, None, body, method)
        if len(rest) == 3 and rest[:2] == ["role-mappings", "clients"] and method in ("POST", "DELETE"):
            client = next((c for c, rep in self.clients.items() if rep["id"] == rest[2]), None)
            if client is None:
                return self._missing("Client not found")
            return self._map(uid, client, body, method)
        return self._missing("unknown path")

    def _effective_client_roles(self, uid: str) -> list[dict[str, Any]]:
        """As Keycloak's admin console's list: the client roles held directly, or through a group (`group_roles`)."""
        held = {(client, role) for client, roles in self.client_mappings.get(uid, {}).items() for role in roles}
        return [
            {"id": f"{c}-{r}", "role": r, "client": c, "clientId": self.clients[c]["id"], "description": None}
            for c, r in sorted(held | {(c, r) for c, r in self.group_roles.get(uid, ()) if c is not None})
        ]

    def _available_client_roles(self, uid: str, params: dict[str, str]) -> list[dict[str, Any]]:
        """As Keycloak's admin console's search: the client roles the user doesn't hold directly, whose role name or
        client ID contains the search text, a page at a time, the client's internal id as `clientId`."""
        search = params.get("search", "").lower()
        first, most = int(params.get("first", 0)), int(params.get("max", 10))
        entries = [
            {"id": rep["id"], "role": name, "client": client, "clientId": self.clients[client]["id"], "description": ""}
            for client in sorted(self.client_roles)
            for name, rep in sorted(self.client_roles[client].items())
            if name not in self.client_mappings[uid].get(client, set())
            and (search in name.lower() or search in client.lower())
        ]
        return entries[first : first + most]

    @staticmethod
    def _missing(why: str) -> httpx.Response:
        return httpx.Response(404, json={"error": why, "detail": KEYCLOAK_BODY})

    @staticmethod
    def _matches(user: dict[str, Any], search: str | None) -> bool:
        if not search:
            return True
        fields = (user["username"], user["firstName"], user["lastName"], user["email"])
        return any(search.lower() in (f or "").lower() for f in fields)

    def _list(self, params: dict[str, str]) -> list[dict[str, Any]]:
        first, most = int(params.get("first", 0)), int(params.get("max", 100))
        users = sorted(
            (u for u in self.users.values() if self._matches(u, params.get("search"))), key=lambda u: u["username"]
        )
        return users[first : first + most]

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        if self.create_status:
            status, answer = self.create_status
            return httpx.Response(status, json=answer)
        for user in self.users.values():
            if user["username"] == body["username"].lower():
                return httpx.Response(409, json={"errorMessage": "User exists with same username"})
            if user["email"] == body.get("email"):
                return httpx.Response(409, json={"errorMessage": "User exists with same email"})
        uid = self.add_user(
            body["username"].lower(),
            first=body.get("firstName"),
            last=body.get("lastName"),
            email=body.get("email"),
            enabled=bool(body.get("enabled")),
            required=tuple(body.get("requiredActions") or ()),
        )
        return httpx.Response(201, headers={"Location": f"{URL}/admin/realms/{REALM}/users/{uid}"})

    def _mappings(self, uid: str) -> dict[str, Any]:
        answer: dict[str, Any] = {}
        realm = [self.realm_roles.get(r, {"id": f"realm-{r}", "name": r}) for r in sorted(self.realm_mappings[uid])]
        if realm:
            answer["realmMappings"] = realm
        clients = {}
        for client, roles in self.client_mappings[uid].items():
            if roles:
                rep = self.clients[client]
                known = self.client_roles[client]
                clients[client] = {
                    "id": rep["id"],
                    "client": client,
                    "mappings": [known.get(r, {"id": f"{client}-{r}", "name": r}) for r in sorted(roles)],
                }
        if clients:
            answer["clientMappings"] = clients
        return answer

    def _effective(self, uid: str) -> set[str]:
        through = [role for client, role in self.group_roles.get(uid, ()) if client is None]
        roles, todo = set(), [*self.realm_mappings[uid], *through]
        while todo:
            role = todo.pop()
            if role not in roles:
                roles.add(role)
                todo.extend(self.composites.get(role, ()))
        return roles

    def _map(self, uid: str, client: str | None, body: list[dict[str, Any]], method: str) -> httpx.Response:
        known = self.realm_roles if client is None else self.client_roles[client]
        names = []
        for rep in body:
            role = known.get(rep.get("name"))
            if not self.accept_any_mapping and (role is None or role["id"] != rep.get("id")):
                return self._missing("Could not find role")
            names.append(rep["name"])
        held = self.realm_mappings[uid] if client is None else self.client_mappings[uid].setdefault(client, set())
        if method == "POST":
            held.update(names)
        else:
            held.difference_update(names)
        return httpx.Response(204)


# The backend with user management, and its operators ---------------------------------------------------------------

TENANT_ADMIN = {"realm_access": {"roles": ["Tenant-Admin"]}}
OPERATORS = {
    "tenant": TENANT_ADMIN,
    "other-tenant": TENANT_ADMIN,
    "admin": {"resource_access": {"scorpio": {"roles": ["Factory-Admin"]}}, "realm_access": {"roles": ["kms-admin"]}},
    "reader": {"resource_access": {"scorpio": {"roles": ["Factory-Reader"]}}},
    "kms": {"realm_access": {"roles": ["kms-admin"]}},
    "client-tenant": {"resource_access": {"scorpio": {"roles": ["Tenant-Admin"]}}},
}
HEADER = {"X-XANA-Request": "1"}
COOKIE = "xana_session"


def users_app(admin_realm: AdminRealm | None = None, configured: bool = True, **settings: Any) -> Any:
    """The backend with sign-in (the operators above, password `<name>-pw`) and, when `configured`, user management
    against `admin_realm`. The realm knows each operator as a user with id `id-<name>`."""
    from app.auth import KeycloakSession
    from app.main import create_app
    from tests.conftest import make_settings
    from tests.session_support import Realm

    admin_realm = admin_realm if admin_realm is not None else AdminRealm()
    for name in OPERATORS:
        if f"id-{name}" not in admin_realm.users:
            held = ("Tenant-Admin",) if "tenant" in name and name != "client-tenant" else ()
            admin_realm.add_user(name, realm=held, user_id=f"id-{name}")
    values: dict[str, Any] = {"keycloak_url": URL, "keycloak_client_id": "scorpio", "llm_provider": "scripted"}
    if configured:
        values |= {"keycloak_user_admin_client_id": ADMIN_CLIENT, "keycloak_user_admin_client_secret": ADMIN_SECRET}
    app_settings = make_settings(**(values | settings))
    session = KeycloakSession(app_settings, transport=httpx.MockTransport(Realm(**OPERATORS)))
    app = create_app(app_settings, session=session, user_admin_transport=httpx.MockTransport(admin_realm))
    app.state.admin_realm = admin_realm
    return app


def sign_in(client: Any, name: str) -> str:
    """Signs in as this operator alone; the session's id."""
    from tests.session_support import api_sign_in

    client.cookies.clear()
    answer = api_sign_in(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return client.cookies["xana_session"]
