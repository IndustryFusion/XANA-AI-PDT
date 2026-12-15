# backend/run-stream Specification

## Purpose
Defines the live connection that lets one or more clients watch a run: it sends the run's current state first and then every change, and tells clients when a run is unknown or the connection is still alive.

## Requirements

### Requirement: Current state first
A client that opens a run's stream SHALL first receive the run's complete current state, and then every step and status change, in the order they happen.

#### Scenario: Join a running run
- **WHEN** a client opens the stream of a run whose observe and hypothesize steps are complete
- **THEN** the first event holds the run with those two steps, and the next events are the validate step, the decide step and the status change

#### Scenario: Status event content
- **WHEN** a run changes status
- **THEN** the status event holds the new status, its state data and the run's summary after the change (including a newly given incident number)

### Requirement: Several watchers
Any number of clients SHALL be able to watch the same run. A slow client SHALL NOT delay the run or the other clients.

#### Scenario: Two clients
- **WHEN** two clients watch the same run
- **THEN** both receive the same events in the same order

#### Scenario: Slow client
- **WHEN** one client stops reading while the run continues
- **THEN** the run and the other client are not delayed. The slow client's stream is closed once its backlog limit is reached, and when it reconnects it receives the current state first.

### Requirement: Unknown runs and liveness
The stream SHALL report an unknown or archived run as an error and then close. While open, it SHALL show that it is alive even when the run is quiet.

#### Scenario: Unknown run
- **WHEN** a client opens the stream of a run identifier that does not exist
- **THEN** it receives an error event with kind `not_found`, and the stream closes

#### Scenario: Quiet run
- **WHEN** a run waits for input for several minutes
- **THEN** the stream stays open and keep-alive messages are exchanged at least every 30 seconds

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
