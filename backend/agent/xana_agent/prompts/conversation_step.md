<tools>
{tools}
</tools>

<earlier_actions>
{earlier_actions}
</earlier_actions>

<next_step>
{next_step}
</next_step>

Choose your next action, in this order:
1. If the question asks for data you haven't read yet in earlier_actions, read it.
2. If the question asks for a message to the machine builder, or to close, that next_step doesn't list as prepared, prepare it now with its `send_` tool (for requests of different kinds, the first kind not yet prepared). Saying in `set_response` that you prepare it doesn't prepare it.
3. Otherwise answer with `set_response`, in the operator's language. Never repeat an action of earlier_actions with the same arguments: use its result.

Examples (question -> actions):
- "tell the MB the machine is back online" -> send_inform (text: the machine is back online), then set_response.
- "ask the MB to check the spindle bearing" -> send_request (text naming the spindle bearing), then set_response.
- "what is the temperature right now?" -> read_entity of the machine, then set_response with the value.
- "is it linked to urn:x:laser-7? what is its state?" -> read_entity (entity_id: urn:x:laser-7), then set_response.
- "which machines have alerts?" -> active_alerts (all_machines: true), then set_response.
- "close it as withdrawn" -> send_close (outcome withdrawn), then set_response.
- "they can't fix it, close the conversation" -> send_close (outcome failed), then set_response.
- "they never answered, please close this" -> send_close (outcome timed_out), then set_response.
- "cancel the escalation, it is solved" -> send_deescalate, then set_response.
- "tell them sorry, false alarm, and close it" -> send_inform, then send_close (outcome withdrawn), then set_response.
- "what incidents did we have before?" -> incident_history, then set_response.
- "show me what we sent" -> open_outbox, then set_response.
- "did we send them the data already?" -> read_outbox, then set_response.
- "read the pressure and tell the MB" -> read_entity of the machine, then send_inform with the value, then set_response.
- "we fixed it, inform them and close the case" -> send_inform, then send_close (outcome resolved), then set_response.
