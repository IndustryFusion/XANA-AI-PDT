# Proposal

Issue: #164

## Why

An operator signed in without Factory-Admin or Factory-Reader on the platform's client may not read the factory's data, yet the Data Explorer, the data overview and every "open in the data explorer" jump still read from the context broker and fail. An operator with Factory-Reader may read but not change the data, yet every change control is offered and only the broker's refusal tells them afterwards.

## What Changes

- The session status says whether the signed-in operator may read the factory's data (Factory-Admin or Factory-Reader) and change it (Factory-Admin), with the roles that may, from the client and realm roles the context broker checks. The broker knows no writer role.
- The backend refuses a change to the factory's data (edit, add and delete attributes, delete an entity, delete by type, import) from an operator without Factory-Admin, before the broker, naming the role. Without sign-in the broker decides, as before.
- Without the right to read, the Data explorer in the navigation, the Data overview tile's title, entity names that link into the explorer and every "open in / go to … in the data explorer" menu item are greyed out with the reason as their tooltip; the Data Explorer page and the data overview say why and read nothing from the broker.
- The health checks separate availability from access: the context broker's availability is its health endpoint asked without a token, and the MQTT broker's that it can be reached; only availability makes the platform degraded. What the signed-in operator may do (read, change, live updates) is reported apart: a missing role is neutral information, a role the broker refuses is an access problem (likely a misconfiguration), neither degrades the platform. A broker outage stays degraded for everyone.
- A dependency that isn't set up -- a dataspace without its gateway, client or participant credential, or no IFRIC registry -- is `not_configured`: neutral, and out of the overall health. A configured one that is down stays degraded.
- Without the right to change, Import, Delete by type, adding, editing and deleting attributes and deleting entities are greyed out with the reason as their tooltip, and the raw JSON is read-only.

## Capabilities

### Modified Capabilities
- `backend/service-runtime`: new requirements **Availability apart from access** and **The operator's access in the health report**; **Every connection in the health report** and **The context broker's answer in its check** move the operator's refusals to access.
- `operator-ui/system-health`: new requirements **Your access** and **Not configured**.
- `operator-ui/dashboard`: new requirement **Access beside the health**.
- `backend/authentication`: new requirement **Rights on the factory's data**.
- `backend/explorer-api`: new requirement **Changes need the write role**.
- `operator-ui/data-explorer`: new requirements **Reading the factory's data needs a read role** and **Changing the factory's data needs the write role**.

## Impact

- `backend/app/auth.py`, `backend/app/api/ngsi.py`: the rights in the session status and the refusal of changes.
- `backend/app/health.py`, `backend/app/events/subscription.py`, `backend/app/main.py`: availability apart from access, not configured, and the refused machine watch.
- `frontend/src/app/` (session, explorer links, header), `frontend/src/features/` (explorer, dashboard, alerts, system), `frontend/src/ui/`: the greyed-out entry points and controls, "Your access" and "Not configured"; `frontend/src/data/`: the shapes of the session and the health report in the interface and both sources.
- `helm/README.md` (the broker's check) and `backend/README.md` (the write role).
- Affected sections of architecture.md: the System row in the table of UI areas (dependency health and the operator's access), the Data explorer row (greyed out without the roles), and the `/api/ngsi/*` row in the table of endpoints (changes need Factory-Admin).

## Out of Scope

- Reading the rights from anywhere but the token the backend holds.
- Hiding the data in other areas (alerts, incidents) that do not read from the context broker.
