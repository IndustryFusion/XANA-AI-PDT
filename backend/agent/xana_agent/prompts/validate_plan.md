Machine:
<machine>
{machine}
</machine>

Issue:
<issue>
{issue}
</issue>

Hypotheses:
<hypotheses>
{hypotheses}
</hypotheses>

Entities you may check (only these):
<entities>
{entities}
</entities>

Signals with history:
<signals>
{signals}
</signals>

Already collected (2 h baseline of the attributes that changed):
<collected>
{collected}
</collected>

Plan targeted checks that would confirm or refute each hypothesis. Prefer data not collected yet: components, sub-assemblies and related signals that could produce the symptom. For each check, say in its rationale which data pattern would confirm and which would refute the hypothesis. Leave out the checks of a hypothesis that the collected data already supports or refutes well:
- queries: an attribute history query (entity ID, attribute, window in hours, aggregation interval in minutes);
- lookups: a fresh read of an entity's current values.
Tie each check to a hypothesis ID. Use at most 2 queries and 1 lookup per hypothesis, {max_queries} queries and {max_lookups} lookups in all, and only the entities listed.
