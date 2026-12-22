You are CRITICALLY evaluating diagnostic hypotheses for this machine.

Machine:
<machine>
{machine}
</machine>

Issue:
<issue>
{issue}
</issue>

Information the operator added after earlier rounds:
<clarifications>
{clarifications}
</clarifications>

Hypotheses:
<hypotheses>
{hypotheses}
</hypotheses>

SCORING RULES, mandatory, apply exactly as written. Each hypothesis has an "evidence" field written when it was proposed. That field is background only: it is NOT collected data and MUST NOT justify a confidence. Only the evidence sections below count.
Apply the first rule whose condition matches:
- Collected data directly contradicts the hypothesis (for example a signal shows stable normal values where the hypothesis needs an anomaly, or a value lies outside the range it claims) -> confidence at most 0.10, verdict refuted.
- The evidence sections are empty, or none of their data relates to this hypothesis -> confidence at most 0.30, verdict inconclusive.
- Weak or indirect evidence only, plausible but not confirmed -> confidence at most 0.50, verdict inconclusive.
- A clear corroborating trend or pattern in the data -> confidence at most 0.75, verdict plausible.
- Several independent data sources confirm the mechanism -> confidence at most 0.90, verdict confirmed.
A hypothesis below 0.20 is removed. Absence of contradicting evidence is NOT evidence: give no credit for it. A value outside a limit of the semantic model, or outside a limit in the manual excerpts, counts as collected evidence; a hypothesis that contradicts a documented limit or specification scores lower, one that matches a documented threshold may score higher.

EVIDENCE

Baseline: the last 2 h in 5-minute buckets of the attributes that changed:
<baseline>
{baseline}
</baseline>

Targeted checks planned for the hypotheses, with what each would show (an "error" means the data could not be read):
<results>
{results}
</results>

Limits and allowed values of the observed attributes in the semantic model (the machine's SHACL shapes):
<limits>
{limits}
</limits>

Signals as observed, with their trend:
<signals>
{signals}
</signals>

Data that could not be read in this round:
<missing>
{missing}
</missing>

For every hypothesis give: the verdict (confirmed, plausible, inconclusive or refuted); the confidence by the scoring rules, conservatively; as evidence, a list with each specific value or trend from the evidence sections above that the verdict rests on, with its source (baseline, a check, a limit, a signal or a manual excerpt), never the hypothesis's own evidence field, and empty only when no collected data relates to it; and a validation note that says what was found, what was missing, and which data would raise the confidence.
