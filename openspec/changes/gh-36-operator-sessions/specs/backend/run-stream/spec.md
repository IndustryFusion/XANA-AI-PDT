# Spec Delta

## ADDED Requirements

### Requirement: Pages from another origin
The run stream SHALL refuse a handshake from a web page of another origin, as the live-update stream does: with sign-in off, an origin other than the backend's own and not listed in `WS_ALLOWED_ORIGINS`; with sign-in on, any origin but `PUBLIC_URL`'s and the listed ones, and a missing one. A refused handshake SHALL receive no event.

#### Scenario: Another site, sign-in off
- **WHEN** sign-in is off, and a page of `https://evil.example` opens `/ws/run/{id}` of a running run
- **THEN** the handshake is refused, and no event of the run is sent

#### Scenario: The UI, sign-in off
- **WHEN** sign-in is off, and the UI opens `/ws/run/{id}` through its own proxy or the development server
- **THEN** it is accepted, and the run's current state arrives first

#### Scenario: Another site, sign-in on
- **WHEN** sign-in is on, and a page whose origin isn't `PUBLIC_URL`'s opens `/ws/run/{id}` with the operator's session cookie
- **THEN** the handshake is refused, and no event of the run is sent

#### Scenario: Without an origin, sign-in on
- **WHEN** sign-in is on, and a client without `Origin` opens `/ws/run/{id}` with a valid session cookie
- **THEN** the handshake is refused
