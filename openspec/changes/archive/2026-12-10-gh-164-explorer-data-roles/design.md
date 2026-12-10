# Design

## Context

The context broker grants the factory's data by role on the platform's client: Factory-Admin reads and changes, Factory-Reader only reads. The broker checks client and realm roles. The backend forwards the signed-in operator's token to the broker, so the broker already enforces both rights. The UI doesn't know them, however, and the health report asks the broker with the operator's token. A refused operator therefore looks like a broker outage.

architecture.md describes the System area as "Dependency health" and the `/api/ngsi/*` endpoints as "for operators". This change keeps both and adds the operator's access to them, which conflicts with neither. It changes two existing specs, both through MODIFIED requirements of `backend/service-runtime`:
- The broker's and MQTT's checks no longer depend on the operator.
- A refusal by these two brokers moves from the check to access.

`helm/README.md` describes the old broker check and is updated with the code.

## Decisions

### D1: The rights come from the token the backend holds

The session status reports `may_read_data`, `may_write_data` and the roles that grant them. Both come from the client roles of the platform's client and from the realm roles, the same ones the broker reads. Without sign-in the rights are unknown (`null`), and the UI doesn't grey anything out: the broker decides, as before.

Alternatives:
- *Ask the broker with a probe read and a probe write.* A write probe changes data or relies on an error path. The read probe also costs one request per check, for every operator.
- *A writer role of its own.* The broker doesn't know one, so XANA would allow what the broker then refuses.

### D2: The backend refuses changes before the broker

Every route that changes the factory's data (attributes, entities, delete by type, import) refuses an operator without Factory-Admin with 403, and the message names the role. This also guards clients other than the UI, and a bulk operation never starts half-way.

Alternative: *Leave it to the broker.* That would also be safe, but a bulk deletion or an import would report one refusal per entity.

### D3: Grey out, don't hide

The entry points stay in place, greyed out, and their tooltip names the missing role. The page and the data overview say why and read nothing. Hiding them would leave the operator wondering where the explorer went.

Alternative: *Hide them.* That is shorter, but it doesn't say what is missing or who can grant it.

### D4: Availability apart from access

- **Context broker:** its check asks `/q/health/ready` without a token. Where the broker has no health endpoint (404 or 405), the check reads `/ngsi-ld/v1/types` without a token, and 200, 401 or 403 all mean the broker is up.
- **MQTT broker:** its check is whether the broker can be reached.
- **Access:** the health report lists the operator's access apart, in `access`, and access never changes the overall health. The broker is asked with the operator's token only when the operator holds a read role. Write access comes from the role alone (D1). The cache is kept per operator's rights, so another operator never sees the previous one's access.

Alternatives:
- *Keep the token-based check and lower a refusal to `degraded`.* An outage and a missing role would still look alike, and an operator without a role would see the platform as degraded.
- *A service account for the checks.* There isn't one on every installation, and it says nothing about the operator.

### D5: The machine watch refused to the operator

The machine watch's subscription uses the operator's identity when no service client is configured (architecture.md, machine events). A 401 or 403 on it is a new state, `identity_refused`. The `machine_events` check is then `unknown` and left out of the overall health, and access lists machine events as `no_role` or `refused`. Any other failure stays `failed`, which degrades the overall health.

Alternative: *Leave it degraded.* Every operator without Factory-Admin would see the platform as degraded although nothing is down.

### D6: Not configured

- **Dataspace:** it is not configured when any of these is missing: the gateway address, the client for the connection (the Keycloak address or the client id), or a participant credential, neither in the deployment nor stored by an operator. Its checks are then `not_configured`, which is neutral and left out of the overall health.
- **IFRIC:** it is `not_configured` without its address, or when the dataspace isn't configured.
- **Configured but down:** a dataspace that is set up but down stays `error` or `degraded`.

Alternative: *Only a missing address counts.* An installation that never stored a credential would then always look degraded, although nothing it uses is down.

## Risks

- Roles changed in Keycloak take effect at the next token refresh, which takes up to the token's lifetime. Until then the UI may still grey out an operator who has just been granted a role, or offer a change the broker then refuses.
