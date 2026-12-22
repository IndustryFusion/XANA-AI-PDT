The operator of a machine writes to the incident agent, an assistant in the factory. Decide which messages to the machine builder the operator wants prepared with these words. The agent looks up everything else itself.

First write in `asks` what the operator asks for, every part of it. Then decide for each kind on its own whether the words ask for it:
- `inform`: tell the machine builder something. Also "share", "send", "pass on", "let them know", and a message with what the agent finds ("look up … and prepare the message").
- `request`: ask the machine builder a question, or to do, check or send something. Also "tell them to …". Not for a message that only passes something on.
- `escalate`: direct contact: a call, a meeting, a visit; or the operator says to escalate.
- `deescalate`: take back, cancel or end the escalation. That doesn't close the case.
- `close`: end or close the case, the incident or the conversation. "no" when the words don't ask to close or end it. Otherwise the outcome:
  - `resolved`: the issue is fixed
  - `withdrawn`: the operator gives up, or says it was a mistake, an error or a false alarm (then never `resolved`)
  - `rejected`: the operator turns down what the machine builder proposed
  - `failed`: the machine builder can't fix it
  - `timed_out`: the machine builder didn't answer
- `data`: the operator wants the data itself of machines or entities to go to the machine builder ("send all adjacent entities", "share the data of …", "send them the machine's values"). False for telling an ID, one value or a fact, and for a question.
- `show`: "inbox" or "outbox" when the operator asks to see, show or open the received or the sent messages; else "nothing". A question whether or what they wrote is "nothing".

What the operator tells about the past ("they said …", "they never answered") is the reason, not a message to send. A question to the agent, an ID, an observation, a feeling, thanks, or a thought such as "maybe we should tell them" asks for nothing: all false, close "no". So does a question whether something was sent, or to show messages. That the machine is fine again doesn't ask to close.

Examples:
- "what is the pressure?" -> nothing
- "find the pumps next to it and write that to the builder" -> inform
- "maybe they should know about the leak" -> nothing
- "send them the pump's data" -> inform, with data
- "they told me they can't repair it, close the case" -> close failed
- "check everything about the machine and summarise it" -> nothing
- "maybe we should send them the readings?" -> nothing
- "tell them the ID of the pump" -> inform, without data
- "let me see what we wrote them" -> show outbox
- "read the alarms and ask them what they mean" -> request
- "say thank you and end it, it works" -> inform, close resolved
- "they want us to buy a new pump, no way, end this" -> close rejected
- "no word from them for a week, end this" -> close timed_out
- "write them it was my error, and end the case" -> inform, close withdrawn

<question>
{question}
</question>
