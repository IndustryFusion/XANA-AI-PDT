# backend/live-updates Specification

## Purpose
Keeps a context broker subscription for live entity updates and streams the changes to the browser, leaving nothing behind when it stops.

## Requirements

### Requirement: Subscription for live updates
The backend SHALL create one context broker subscription with an MQTT endpoint on the configured broker, valid for 24 hours, and subscribe to its topic. With sign-in on, it SHALL use the service identity, and start as soon as that identity has a token; with sign-in off, at startup without a token. Callers SHALL NOT be able to choose the addresses.

#### Scenario: After sign-in
- **WHEN** an operator signs in or out
- **THEN** the subscription is neither created, renewed nor deleted for it

#### Scenario: Nobody signed in
- **WHEN** sign-in is on, nobody is signed in, and the service identity has a token
- **THEN** the subscription exists, carries the service identity's token, expires within 24 hours, and the backend is subscribed to its topic

#### Scenario: No service client
- **WHEN** sign-in is on, and no service client is configured
- **THEN** no subscription is created, whoever signs in, and the state is `not_configured`, saying that live updates need the service client

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** the subscription is created at startup, without a token

### Requirement: Renewal
The backend SHALL renew the subscription when the token rotates and before it expires, without a gap in updates. If the subscription has gone, it SHALL create it again.

#### Scenario: Token rotates
- **WHEN** the service identity's token is renewed
- **THEN** the subscription carries the new token, and updates continue past the old token's expiry

#### Scenario: Close to expiry
- **WHEN** the subscription has less than an hour left
- **THEN** its expiry moves to 24 hours from now

#### Scenario: Removed in the broker
- **WHEN** the subscription no longer exists in the context broker
- **THEN** it is created again within a minute

### Requirement: Nothing left behind
The backend SHALL delete its subscription on shutdown, and SHALL remove subscriptions an earlier process left, when it next starts. An operator's sign-out SHALL NOT delete it.

#### Scenario: Sign-out
- **WHEN** an operator signs out
- **THEN** the subscription stays, and the other operators' streams go on

#### Scenario: Shutdown
- **WHEN** the backend shuts down
- **THEN** the subscription is deleted

#### Scenario: Earlier process
- **WHEN** a process ended without deleting its subscription
- **THEN** the next start with the service identity removes it, and exactly one remains, also if the first attempt to list subscriptions fails

#### Scenario: Sign-out or shutdown during a create
- **WHEN** the backend stops while a subscription is being created, whether or not an operator signs out meanwhile
- **THEN** no subscription stays in the broker

### Requirement: Stream to the browser
`/api/ngsi/ws` SHALL send each change as the changed entity's ID and attributes, filtered by the type or IDs the client states. Attribute names SHALL be unchanged. With sign-in on, it SHALL send changes only to a client whose session is valid and whose operator has a read role, and SHALL close the stream when that session ends.

#### Scenario: Matching change
- **WHEN** a client watches an entity and that entity changes in the context broker
- **THEN** the client receives its attributes with no reload

#### Scenario: Other entities
- **WHEN** another entity changes
- **THEN** the client does not receive it

#### Scenario: Many clients at once
- **WHEN** several clients watch while many changes arrive
- **THEN** each receives all of its changes, in order

#### Scenario: Slow client
- **WHEN** one client stops reading
- **THEN** the others are not held up, and that client is closed rather than silently losing changes, also when its socket is full and nothing can be sent to it

#### Scenario: Shutdown with a client that stopped reading
- **WHEN** the backend is told to stop while a client has stopped reading
- **THEN** it stops within 30 seconds, and the subscription is deleted

#### Scenario: Page from another origin
- **WHEN** sign-in is off, and a web page from another origin than the backend's, and not configured as allowed, opens the stream
- **THEN** it is refused

#### Scenario: Page from another origin under sign-in
- **WHEN** sign-in is on, and a page whose origin is neither `PUBLIC_URL`'s nor listed in `WS_ALLOWED_ORIGINS` opens the stream, with or without a session cookie
- **THEN** it is refused before the handshake is accepted, as *Origin of the streams* says

#### Scenario: The UI's own page
- **WHEN** the UI opens the stream through the development server, or through its own proxy
- **THEN** it is accepted

#### Scenario: Not a notification
- **WHEN** a malformed message arrives on the topic
- **THEN** it is dropped and streaming continues

#### Scenario: Operator without a read role
- **WHEN** sign-in is on, and an operator with neither Factory-Admin nor Factory-Reader opens the stream
- **THEN** it is refused, naming the roles, and no change is sent

#### Scenario: Session ends while streaming
- **WHEN** an operator's session ends by sign-out or failed refreshes while their stream is open
- **THEN** their stream is closed, and the other operators' streams go on

#### Scenario: The read role is taken away while streaming
- **WHEN** a refreshed token holds no read role any more while the operator's stream is open
- **THEN** the stream closes with 4403, and the other operators' streams go on

### Requirement: State of live updates
`/api/ngsi/subscription-health` SHALL report what the backend knows about delivery, the state and a readable reason. `ok` means that the backend is connected and subscribed, and that no change is known to have gone missing. The context broker reports nothing about MQTT failures, so the report SHALL say whether delivery has been confirmed by a change arriving. It SHALL NOT hold the endpoint or a token.

#### Scenario: Working
- **WHEN** the subscription is active and the backend is connected
- **THEN** the status is `ok`, with the expiry, and until a change has arrived the reason says that delivery isn't confirmed

#### Scenario: Context broker can't reach the MQTT broker
- **WHEN** a change made through this backend doesn't arrive within 15 seconds
- **THEN** the status is `unavailable`, and the reason names what to check

#### Scenario: A write that changed nothing
- **WHEN** the context broker answers a write through this backend without changing anything, such as an upsert with every entity rejected
- **THEN** no notification is expected, and the status doesn't become `unavailable`

#### Scenario: A message that is no notification
- **WHEN** a message arrives on the topic that isn't a valid notification of a change
- **THEN** it doesn't count as delivery

#### Scenario: Topic refused
- **WHEN** the MQTT broker accepts the connection and refuses the topic
- **THEN** the status is `unavailable`, and the reason says so

#### Scenario: Broker unavailable
- **WHEN** the MQTT broker cannot be reached
- **THEN** the status is `unavailable`, the reason says so, and every other route keeps working

#### Scenario: Broker returns
- **WHEN** the MQTT broker returns
- **THEN** the backend reconnects by itself, the status returns to `ok`, and updates resume

#### Scenario: Refused
- **WHEN** the broker refuses the service identity's token
- **THEN** the status is `unavailable`, and the reason says the service client needs a read role on the platform's client

#### Scenario: After sign-out
- **WHEN** an operator has signed out
- **THEN** the state is unchanged

#### Scenario: Not configured
- **WHEN** sign-in is on, and no service client is configured
- **THEN** the status is `not_configured`, and the reason says that live updates need the service client

#### Scenario: Context broker unavailable
- **WHEN** the subscription cannot be created or renewed
- **THEN** the status is `unavailable`, and the backend keeps trying

### Requirement: Checking the subscription
At least once a minute, the backend SHALL check that the live-update subscription is still in place: by reading it by its ID, or, when that read is refused with 401 or 403, by finding it in the broker's list of subscriptions, or else by renewing it. A refused read by ID alone SHALL NOT make live updates `subscription_failed`, and SHALL NOT count as the subscription being gone.

#### Scenario: Read by ID refused, the list works
- **WHEN** the broker refuses reading the subscription by its ID with 403, and lists it
- **THEN** the check doesn't make live updates `subscription_failed`, the state is the one delivery reports, such as `active`, over several checks, and nothing is created or renewed for that

#### Scenario: Read by ID and list refused, renewal works
- **WHEN** the broker refuses reading the subscription by ID and listing subscriptions, and accepts its renewal
- **THEN** the check doesn't make live updates `subscription_failed`, and the state is the one delivery reports, such as `active`

#### Scenario: In place again after a failed check
- **WHEN** a check found live updates `subscription_failed`, and a later check finds the subscription in place by any of the three ways
- **THEN** the state is again the one delivery reports, such as `active`

#### Scenario: Gone, while the read by ID is refused
- **WHEN** the broker refuses reading by ID, and the subscription isn't in its list, or a renewal is answered as not found
- **THEN** the subscription is created again within a minute

#### Scenario: Nothing works
- **WHEN** the broker refuses reading by ID, listing and renewing the subscription
- **THEN** the state is `subscription_failed`, and the reason gives the HTTP status of the last answer and, for 401 or 403, that the operator's token lacks access, without the broker's message, the endpoint or a token

#### Scenario: Once a minute
- **WHEN** the read by ID is refused, whether the subscription was then found in place or not
- **THEN** it is checked again a minute later, not at every step in between

### Requirement: Roles of the service client
The service client SHALL need `Factory-Reader` and `Subscriber` on the platform's client, or `Factory-Admin` there, as the context broker lets only `Subscriber` or `Factory-Admin` create, renew and delete a subscription; a refusal SHALL name what it needs.

#### Scenario: Subscription refused
- **WHEN** the context broker refuses to create the subscription with 401 or 403, as it does for a service client with `Factory-Reader` only
- **THEN** the status is `unavailable`, and the reason says the service client needs `Factory-Reader` and `Subscriber`, or `Factory-Admin`, on the platform's client
