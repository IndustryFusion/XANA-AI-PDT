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

### Requirement: The run stream lasts as long as the session
With sign-in on, the run stream SHALL close once the operator's session ends, with code 4401, or once a refresh shows that the operator may no longer read, with code 4403. Nothing of the run SHALL be sent after that. Other operators' streams SHALL go on.

#### Scenario: Sign-out while a run is watched
- **WHEN** operators A and B watch a running run, and A signs out
- **THEN** A's stream closes with 4401 and gets no further event, and B's goes on

#### Scenario: The idle limit while a run is watched
- **WHEN** an operator's session reaches its idle limit while their run stream is open
- **THEN** the stream closes with 4401

#### Scenario: The read role is taken away
- **WHEN** a refreshed token holds no read role any more while the operator's run stream is open
- **THEN** the stream closes with 4403
