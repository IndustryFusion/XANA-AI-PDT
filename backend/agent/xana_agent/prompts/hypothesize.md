Machine:
<machine>
{machine}
</machine>

Issue reported by the operator:
<issue>
{issue}
</issue>

Observations: the values that changed in the last 2 h (if none changed, the current values), with their trend; active alerts with a weight that reflects how likely the alert is related, by its age (1.0 = < 1 h, 0.7 = < 1 day, 0.3 = < 1 week, 0.1 = older); relationship changes (a machine connected to a different component) and text changes; entities created or deleted; and the status of each data source:
<observations>
{observations}
</observations>

Information the operator added after earlier rounds:
<clarifications>
{clarifications}
</clarifications>

Root causes the operator rejected, with their reasons:
<rejected>
{rejected}
</rejected>

You are a diagnostics AI for industrial machines. Generate 2–3 hypotheses for the root cause, ranked by confidence. For each, give a short title, a confidence from 0 to 1, and the observations it rests on as evidence. Weight alert evidence by its weight. Where manual excerpts provide specific thresholds or failure modes, use them to sharpen the hypotheses and their evidence. Prefer hypotheses that align with or explain deviations from the documented normal operating conditions. Do not propose a rejected root cause again. Use the added information where it is relevant.
