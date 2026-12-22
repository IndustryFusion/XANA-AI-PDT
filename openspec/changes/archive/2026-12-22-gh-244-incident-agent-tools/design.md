## Context

The incident agent is a graph of its own beside the read-only diagnosis: it reads, prepares messages the operator reviews and sends, and keeps nothing between turns. Until now its data tools accepted only the run's machine and the entities the run observed, a model picked one action per step from a form (`AgentAction`), and its turn ended after 6 calls. A message to the machine builder carried text; data left the factory only with the support request (filtered to the tier and the gateway's access) or with a grant answering the machine builder's request (which approves the capability first). The dataspace's contract is `protocol.md` of the dataspace repository; this change doesn't touch it. What was missing is described in proposal.md, "Why".

Identities as they stand: a question an operator asks carries that operator's token; triggered runs and the subscriptions carry the service identity's token (`KEYCLOAK_SERVICE_CLIENT_ID`, which holds `Factory-Reader` and `Subscriber`); the history store, the alert service and the memory database are read with the backend's own credentials whoever asks.

## Goals / Non-Goals

**Goals:** the agent can look up what the operator could look up, of any machine, and answer from it; it prepares the messages the operator asks for, all of them and no others, with a small local model; an operator can share entity data in the conversation without waiting for a request, seeing first whose data it is; what went out is kept as it went out.

**Non-Goals:** letting the agent send; changing the protocol, the gateway or the tiers; an index of links in the context broker; limits on stored copies.

## Decisions

### D1. Any machine, read with the asker's identity

The allow-list of the run's entities is removed. Broker and ontology reads carry the requesting operator's token, so the broker decides what they may see; the alert service, the history store and the memory database are read with the backend's credentials, as the Alerts and Incidents areas already are for the same read role. Lists are cut at 20 and long results keep their first items and count the rest (6000 characters), so a large factory doesn't blow the prompt.

Alternatives: keep the allow-list and widen it to everything linked to the machine, which still refuses the machine the operator names by its ID; check each ID against the run's observe step, which is the refusal the issue reports.

### D2. The review reads as the service identity

A review runs from the inbox poller, outside any request. The agent is now built with the service identity's context and ontology whenever no operator is the current one (`own = current_operator() is None`), instead of only for triggered runs. Before, a review of a run an operator started read the broker with no token, which a broker that requires one refuses, so such reviews read nothing.

Alternatives: the token of the operator who started the run while their session lasts, as the run's rounds do, which leaves the review empty once they signed out and makes it depend on who started the run; no token as before, which keeps the review blind; no reads in reviews, which removes what the review is for.

### D3. The model's own tool calls, with the form as fallback

Ollama, Anthropic and OpenAI without another server address get the tools bound (`bind_tools`) and a dialogue of calls and results; each result carries the question and what is still to prepare, because a small model forgets the second half of a question. An Ollama model is copied with temperature 0 when it has none (the backend sets none, so this is every Ollama model). An error "does not support tools" switches the turn to the form; an OpenAI-compatible server always gets the form, since its tool calls aren't reliable. The agent is built per turn, so each turn tries tool calls first again.

Alternatives: the form only, with a stronger prompt, which the model test suites showed losing the second message and claiming messages; tool calls only, which drops OpenAI-compatible servers.

### D4. The wanted messages decided once

A structured first step (`MessagePlan`, one field per kind, since a small model decides better kind by kind than in a list) reads the question once. The dialogue then offers only the send tools still missing, overrides a close's outcome with the decided one, and holds the answer back while a wanted message is neither prepared nor refused by the state rules. Reviews and the form skip this step; they keep the earlier behaviour, where the model decides and all send tools are offered first.

Alternatives: let the model decide during the dialogue, which a small model changes from step to step; keyword rules, which miss "write them it was my error, and end the case".

### D5. Guards and bounds for small models

8 calls with a result and 14 model steps (repeated calls count as steps, not calls); the last step offers only the answer. A repeated call (the run's machine named or left out alike) isn't run and isn't offered for the next step. An answer claiming a message that wasn't prepared is sent back once, a tool call written as text is no answer, a wanted message is reminded at most twice. Two prepared messages that say nearly the same (40 characters, four fifths alike) become one, a request when the second asks something.

Alternatives: deduplicate by exact text, which a reworded message escapes; more calls, which lets a looping model run longer; no reminder limit, which can end in the canned answer instead of the model's.

### D6. Entity data as a file message before the text

The protocol's messages carry a payload; files go through `POST /outbox/files`. The data goes first, in the same conversation and in reply to what the inform replies to, so the text can refer to it. `twin:direct` for the machine alone, `twin:adjacents` otherwise, the capabilities the gateway already knows. The backend reads the machine's related entities again when sending and refuses any other ID before anything is sent or approved.

Alternatives: data in the message payload, which the protocol's files route exists to avoid; text first, which leaves the machine builder reading about data not yet there; any entity of the factory, which turns the composer into an export of the whole broker.

### D7. Entity data only as confirmed, within the tier, never past a denial

A message with `entities` is checked before anything goes out: the deployment's tier (`TIERS[DATA_SHARING_POLICY]`) must include the capability and the gateway's access must not be `denied`, else it is refused as `conflict` with the reason. Without `confirmation` the backend answers HTTP 428 with `details.preview` (machine builder, capability, tier, entities, file names, access, whether an approval is needed) and its `digest`, a SHA-256 over the preview and the run; the UI shows it in a dialog and sends again with `confirmation: {digest, carry_over}`. A digest that doesn't match what would go now (other entities, another machine builder, another access) is refused with the current preview. When the access is neither `auto` nor `approved`, the send sets `approve`, sends the files and the text, and then sets `reset`, unless `carry_over` is true; it resets also when the files or the text fail. The step's `approval` says `unchanged`, `taken_back`, `kept` or `take_back_failed`.

The gateway has no per-message authorization for files: `POST /outbox/files` takes a capability, and access is a policy per consumer and capability (`approve`, `deny`, `reset`). A one-off is therefore approve, send, reset, as a failed grant already resets (`_withdraw_approval`). `reset` returns the capability to the gateway's default (`on-request` for `twin:adjacents`), so a status that was `pending` before reads as the default afterwards.

Alternatives: approve silently and lastingly (the earlier behaviour), which overrode denials and the tier and outlived the incident; refuse unless already approved, which splits one decision between the composer and the Dataspace page; a separate preview route, which could drift from what the send does, where the send itself answering what it would send can't; confirming by echoing entities and receiver instead of a digest, which misses a change of access between preview and send.

### D8. A copy of what was sent

The exact files of a grant and of a message's data are zipped and stored with their message ID in the table of received files, and served by the existing route. A regenerated file would hold today's values, not what the machine builder got.

Alternatives: regenerate on download; keep only the list of entities.

### D9. Related in any direction, by reading the entities

NGSI-LD has no query for "any relationship pointing here". The context source keeps its `partOf` and `measures` queries and then, while fewer than wanted are found, reads all entities in ID order, 1000 a page, up to 20,000, and keeps those with a relationship to the machine. It serves every reader of related entities, the diagnosis included, so the support request, a grant, the approval panel and the agent agree on what "linked" is.

Alternatives: a configurable list of inverse relationships, which misses a model's own names such as `hasFilter`; an index kept from live updates, which is a component of its own; a per-caller scan only in the agent, which lets the agent and the grant disagree.

### D10. Whose data before deciding

`GET /api/agent/related-entities/{id}` lists the IDs a grant of related entities would send, read now; the preflight adds them to its related-entities item. The approval panel and the composer's checkbox list ask for them when shown.

Alternatives: store them in the run when the request arrives, which goes stale; only in the preflight, which the approval panel doesn't call.

## Conflicts with architecture.md and existing specs

- **backend/conversation-agent, "Tools":** "limited to the run's machine and the entities observed in it" and the scenario "An entity outside the run" are replaced; "goes on past 6 calls" becomes 8 calls with a result or 14 steps. The scenario "Unknown tool, too many calls" said the turn ends with a reply; in the form an unknown tool has been a failure of the model (`test_an_unknown_tool_ends_as_a_failure_of_the_model`), which the delta now says.
- **backend/machine-events, "Service identity":** "use it only for the subscriptions it keeps for itself and for triggered runs" doesn't allow the review of a run an operator started; modified.
- **architecture.md, "Key Design Decisions", "Policy-enforced data sharing":** "Every outbound file transfer passes through `apply_policy()`" names only the support request's filter. Entity data with a message passes the same tiers (D7), refused rather than stripped, so the sentence stays true; the tasks reword it to name both, the operator's confirmation and the approval for one send.
- **architecture.md, "Key Design Decisions", "Structured output throughout", and "Agent Runtime", "Model calls":** the agent's dialogue uses the model's tool calls, not a structured answer; its first step stays structured. The tasks add the exception.
- **architecture.md, "Agent Runtime", "Conversation agent":** "data tools limited to the entities observed in the run" is replaced; the tools, bounds, the first step and entity data are added by the tasks.
- **architecture.md, "Tool Layer":** the context source's row names only `partOf` and `measures`; the tasks add the bounded read of all entities.
- **architecture.md, "API Layer":** `conversation-act` lacks `entities`, `message-files` says "of a received message", and `related-entities` has no row.
- **backend/README.md:** the read role's sentence "A run reads with that operator's token, so a reader reads nothing they couldn't read on the platform" doesn't cover the review; the agent's paragraph and the routes table lack the new tools and `entities`. Neither architecture.md nor backend/README.md is updated on the branch; the tasks update both.
- **backend/diagnostic-workflow, observe:** "up to 11 directly related entities" stays, but which entities are related now includes those pointing to the machine through any relationship (new requirement "Related entities in any direction").

## Decisions confirmed in review

- **The review reads as the service identity, whoever started the run.** Intended: the review of an incoming message reads with the service client (`Factory-Reader`), also in a run an operator started, where it read with no token before. What it reads goes into the review's internal message, which every reader of the run sees; on the platform's roles that is no more than a reader of the run may read.
- **A copy of sent data is kept up to 50 MB**, the limit of a received file. Above it the data still goes, and the step lists the files and says the copy was not kept, so the database doesn't grow without bound.
- **The search for linked entities keeps its hard cap**: 1000 entities a page, at most 20,000, stopped once enough are found. An index of the broker's relationships is left out of this change.
- **Intended as they are:** the agent reading any machine; the bounds; the fallback without the first step; refused acts in the plan counting as done; reviews without data; the order of data and text; lists read when shown; the demo's leniency; temperature 0; claims recognised in English and German; `open_inbox` and `open_outbox` only showing.
- **Entity data goes only as the operator confirmed it, within the tier and never past a denial** (D7). An explicit `denied` is never overridden and refuses the send before anything goes out; a tier that excludes the capability (related entities under `minimal`) refuses it with a reason naming the tier. Before anything goes, the operator confirms in a dialog which entities and files go to which machine builder; the backend refuses a message with entities without that confirmation, or with one for other data or another machine builder, and answers what would go. An approval the send needs is taken back after it, and when the files or the text fail, unless the operator checked "Also allow <machine builder> this data for later requests" (off at first) in that dialog. The incident agent only prepares such a message; it never sends data without the confirmation.

## Behaviours to weigh in review

- **The review reads as the service identity, whoever started the run** (`backend/app/main.py:281-284`; `backend/tests/test_triggered_identity.py::test_the_review_of_a_run_an_operator_started_can_read_too`). Before, a review in a run an operator started read the broker and the ontology with no token. Now it reads with the service client, which holds `Factory-Reader`: on today's roles that is what any reader of the run may read, but it no longer depends on the starter's rights or session. What it reads, of any machine, lands in the review's internal message and suggestions, which every reader of the run sees. With sign-in off nothing changes: the service identity needs `KEYCLOAK_URL` (`backend/app/events/identity.py:55`), so the token stays none.
- **The agent reads any machine, whatever the run** (`backend/agent/xana_agent/conversation/__init__.py:626`, no allow-list; `_turn` in `conversation.py` passes no entities). The broker limits a question to the asker's token; the alerts of all machines (`__init__.py:625`) and the incident history of all machines, with their conversations (`backend/app/memory/store.py:513-528`), come with the backend's credentials, as the Alerts and Incidents areas give them to the same read role. What it reads can go into a prepared text, which no tier filters.
- **Every read of related entities may page through the broker** (`backend/agent/xana_agent/sources/ngsi.py:117-122, 139-150`). The scan runs whenever fewer than wanted are found, which with 20 wanted (11 in observe) is nearly always: up to 20 requests of 1000 entities, without a cache, on each observe round, preflight, opening the approval panel or the attach list, grant, data send, and the agent's `read_related`, `find_entities` and attaching.
- **Bounds.** Repeated calls count as steps but not calls; an answer that is sent back counts as a call (`__init__.py:486-534`). The canned answer ("I prepared …" or "narrower question") now comes only when 14 steps pass without an answer that is taken.
- **The fallback is not the dialogue.** Without tool calls there is no first step (`__init__.py:389`): all send tools are offered, nothing is reminded, the same-message rule is off, and no message gets entity data (`_attached` returns none without the plan, `__init__.py:559`). A model that fails with "does not support tools" changes to the form after the first step ran, so it keeps the plan (`__init__.py:386-406`); an OpenAI-compatible server never has one (`backend/agent/xana_agent/conversation/tools.py:171-176`).
- **Refused acts in the plan count as done.** A wanted act the state rules forbid is still offered, refused with the reason, and then counts as handled (`__init__.py:451-465, 531`); a send tool for a message not wanted prepares nothing. After two messages were found alike, both inform and request count as refused, so a wanted request isn't reminded.
- **Reviews never attach data and decide nothing first** (`conversation.py:620`, `asked=False`).
- **Size.** `entities` takes up to 50 IDs, but only the machine and at most 20 related can pass. The file holds the full entities and their alerts. Copies of grants (a day's history included) and of message data are stored without a size limit (`store.py:110-116`) and downloaded by message ID with the read role.
- **The copy is stored before the step** (`conversation.py:737-760, 1035-1037`): if storing fails after the gateway accepted the files, no step records them; for a grant, approving again sends the files again.
- **Data goes first.** When the text fails, the data stays sent and recorded, and the error says so; an approval the send set is taken back then too.
- **A one-off approval is a short window.** The gateway has no authorisation per message, so between the `approve` and the `reset` of one send the machine builder holds the capability at the gateway and could fetch that data on its own. In that window, another run's send to the same machine builder reads the capability as approved; its confirmation was for the access it saw, so a preview taken during the window and sent after it is refused as not matching. A `reset` that fails is logged and the step says to reset it on the Dataspace page.
- **Lists read when shown.** The approval panel's and the composer's lists are read when they open; the grant and the send read the related entities again, and may find others. A suggestion's entities are shown checked even if no longer linked; the backend refuses them when sending.
- **The demo is more lenient.** The mock accepts any entities and its preflight names no entities. It previews, confirms and refuses as the backend does, with the tier `minimal` and the access of the mock's dataspace policies, so only the machine's own data goes, and that is `auto` by default: the carry-over choice shows in the demo only after the operator changes that policy.
- **Temperature 0 on Ollama is always on in the agent**, since the backend never sets one (`tools.py:179-182`, `backend/app/config.py:430-438`).
- **Claims are recognised in English and German only** (`__init__.py:247-251`).
- **`open_inbox` and `open_outbox` only show.** They used to return the messages; earlier cases and prompts that expect them to read must use `read_inbox` and `read_outbox`.

## Risks / Trade-offs

- [The scan loads the broker on large installations] → bounded at 20,000 entities and stopped once enough are found; an index is left out of scope.
- [An approval kept for later requests outlives the incident] → it is kept only when the operator checks it in the dialog, which says so; resetting it stays on the Dataspace page.
- [The service identity's view in a run's review] → its client holds `Factory-Reader` only; a narrower client role is the operator's choice.
- [A small model still ignores a wanted message] → after two reminders the answer says which message is missing.

## Migration Plan

No data migration: new steps carry new fields, older steps stay readable. Rollback removes `entities` (a client sending it would get a validation error), the route and the tools; copies already stored stay in the files table, and approvals an operator kept for later requests stay at the gateway until reset there.
