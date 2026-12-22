## Context

A round runs observe → [retrieve_manuals] → hypothesize → [retrieve_evidence] → validate → decide. Observe reads up to 20 entities and 24 hours of history and passes every numeric value on; alerts are weighted by severity and a 24-hour half-life. Validation plans up to 6 history queries and 3 lookups for the whole round and lets the model score freely. Decide keeps the model away from the score: the root cause is the leading hypothesis that is neither refuted nor rejected, and below the threshold a second prompt writes a question. Past incidents come from the same machine, then from machines of the same type. The run view shows the header, then the panel of the waiting state, then steps, hypotheses and decision. All agent tests use a scripted model.

## Goals / Non-Goals

**Goals:** a confidence that rests on collected data and can't be raised by the model's own words; observations that show what changed; a decision the operator can act on in either case; a way to measure prompts against a real model; a run view that ends with what the operator must answer.

**Non-Goals:** the conversation with the machine builder by the dataspace protocol; the incident agent's rework; a tool-calling validation; running the model suites in CI.

## Decisions

### D1. Validation in four phases, the baseline first

Before planning, the step reads the last 2 hours in 5-minute buckets of up to 15 signals that changed during observe, and keeps those whose bucket values vary. The plan is told what the baseline holds and asked for data not collected yet, with a rationale per check (what would confirm, what would refute). Checks are bounded per hypothesis (2 queries, 1 lookup) and per round (6, 3), so one hypothesis can't use the round's whole budget.

Alternatives: the model plans everything, as before, which spends checks on what observe already saw; a fixed set of checks per hypothesis kind, which needs a taxonomy of hypotheses the agent doesn't have; only a round budget, which lets the first hypothesis take every check.

### D2. Fixed scoring rules, and their caps enforced in code

The judge's prompt holds five rules with a cap each (0.10, 0.30, 0.50, 0.75, 0.90). The step then applies the caps by verdict (refuted 0.10, inconclusive 0.50, plausible 0.75, confirmed 0.90), and 0.30 to every hypothesis when the round collected nothing at all: no baseline, limit, passage or readable check. The model's value is kept beside the lowered one. A hypothesis below 0.20 is removed and listed in the step.

Alternatives: trust the model's scores, which a small model inflates; caps per hypothesis by its own cited evidence, which a model fills with restated claims; a separate scoring call, which doubles the cost and has the same weakness.

Cost: the "no related evidence, 0.30" rule holds per hypothesis only in the prompt; in code the 0.30 cap applies only when the whole round collected nothing. A hypothesis the judge calls inconclusive with unrelated data can keep up to 0.50.

### D3. The judge cites the values; the proposal's evidence is kept apart

The judge lists each value or trend it relied on, with its source. That list replaces the hypothesis's evidence, and the evidence it was proposed with is kept as `proposed_evidence`. An empty list stays empty.

Alternatives: keep the proposal's evidence and add notes, which shows the operator claims as if they were data; fall back to the proposal's evidence when the list is empty, which the suites showed hides a judgment without data.

### D4. The semantic model's limits as evidence

The ontology's hints (range or allowed values) for up to 12 type and attribute pairs of the observed signals go to the judge with the current value. The backend passes its ontology client as the limit source: the operator's for an operator's run, the triggered one for an event's run, so the read carries the same identity as the run's other reads. Each read has 5 seconds; a failure leaves the pair out.

Alternatives: the limits in observe, which would send them to hypothesize too and lengthen every prompt; only the manuals' limits, which many machines don't have; asking the conversation agent's ontology tools, which needs a tool loop.

### D5. Observe passes what changed, alerts weighted by age

A signal counts as changed when its minimum and maximum in the window differ. Only changed signals go on, all current values when none changed, so the model still sees the state. The backend's rounds read 2 hours, the workflow's own default stays 24 hours for programs that use it alone. Entities drop to 12, alerts are read for the machine and 4 related entities, and an alert's weight is its age bucket alone (1.0, 0.7, 0.3, 0.1).

Alternatives: keep severity in the weight, which ranks an old critical alert over a fresh warning that explains the issue; a continuous decay, which a model reads less reliably than four labelled buckets; pass every value with a changed flag, which still fills the prompt with steady values.

### D6. Decide always asks the model, in its own words

The model names the root cause, the action and the reasoning in every round, given the validated hypotheses, up to three past incidents of this machine only, the passages, and the diagnoses the operator rejected. The confidence stays the highest validated one, so the number shown and the number gated stay the same. When the root cause equals a hypothesis's title (ignoring case and punctuation), the decision keeps its ID; otherwise none. Below the threshold the run asks with one fixed text for more information or a support request; the question prompt is gone.

Alternatives: keep the root cause as the leading hypothesis's title, which can't merge two hypotheses or name what they share; keep a model-written question, which asked things the operator couldn't answer; past incidents of the same type too, which mixed other machines' history into a machine-specific decision.

Cost: a rejected root cause is no longer filtered out in code. The decision prompt tells the model not to repeat it unless new evidence explains why the earlier attempt failed, but a model can still name it again. The approved "Rejection round" required that no rejected root cause become the decision; the delta changes that requirement.

### D7. The model test suites as a gate, not in CI

Three suites, each a provider that builds the model as the backend does and fakes every source, with YAML cases. A backend test runs them only with `XANA_PROMPTFOO=1` and fails a suite below `XANA_PROMPTFOO_RATE` (0.99). The configs name a local model; a provider entry's config can name another to compare.

Alternatives: run them in CI, which needs a model there and makes CI depend on a model's mood; scripted-model tests only, which can't see a prompt a real model misreads; the incident agent's existing `cases.json` evaluation, which checks tool choice only with a scripted model.

### D8. Incident agent: no repeated calls, a clearer prompt

A call that repeats an earlier call of the same turn with the same arguments returns a note instead of running again. The prompt names the close outcomes, says when to prepare a message at once and when to ask first, and keeps the diagnosis out of other answers. These are the fixes the incident agent suite found; the agent's rework stays a later change.

Alternatives: a lower call limit, which also cuts legitimate multi-step turns; leave the agent as it is until its rework, which leaves the suite below its rate.

### D9. The run view ends with the operator's panel

The run is one card: header line, steps as badges with a summary and details on request, hypotheses as cards with a bar, the decision, then the panel. "Your input is needed" in the header scrolls to the panel and focuses it. The decision card is hidden while the run asks for more information, so the operator doesn't act on a tentative cause. The confirmation panel no longer repeats root cause and action, which the decision card shows; it asks "Did this solve the problem?". Escalation from a proposal is offered after "No — still not fixed".

Alternatives: keep the panel on top, which hides the reasoning the panel asks about; a floating panel, which covers the steps on small screens; show the tentative decision below the threshold, which invites acting on a cause the agent isn't sure of.

Cost: the decide step's summary in the feed still reads "Root cause: …" for a tentative decision, so the cause is visible there while the card is hidden.

### D10. Dark by default

XANA starts dark; the choice, "system" included, is stored.

Alternative: follow the system preference, as before, which gives the same installation a different look on every workstation.

## Architectural implications

- The workflow gains an optional sixth source, the limit source, read only. Without it the judge's limits are empty.
- The highest possible validated confidence is 0.90, equal to the default threshold: only a confirmed hypothesis at its cap reaches a proposed resolution with the default setting.
- A round below the threshold makes the decision call instead of the question call; its decide step holds a tentative root cause, which the run view's decision card hides.
- The decide step's `hypothesis_id` can be empty, since the root cause is the model's text.

## Conflicts with architecture.md and existing specs

- **architecture.md, "Agent Runtime":** the node table (observe at most 20 entities and 24 h; validate per round only; decide with similar incidents of the same type and `Question` or `Decision`), "Confidence gate" (the leading hypothesis that is neither refuted nor rejected; the model writes a question) and "Rounds" (decide never proposes a rejected root cause) no longer hold. The change updates them.
- **architecture.md, "Memory Layer":** `similar()` still returns the same machine, then the same type; the decision now asks for the same machine only. The section says so.
- **architecture.md, "Key Design Decisions", "Confidence-gated decisions":** still holds for the number, but the model now writes a decision below the threshold too; it isn't committed or shown as a decision. The paragraph says so.
- **architecture.md, "Frontend":** the Active incidents row (panel order), the `awaiting_input` row (the operator may also close) and `src/ui/` (dark by default) change.
- **backend/diagnostic-workflow, "Rejection round":** the guarantee that a rejected root cause never becomes the decision is replaced by an instruction to the model (D6).
- **backend/diagnostic-workflow, "Confidence-gated decision":** the scenario with 0.92 can't occur under the caps; it becomes 0.9.
- **operator-ui/run-view, "Documents a decision relied on":** the documents move from the confirmation panel to the decision card.
- **operator-ui/run-simulation, "Document retrieval in simulated runs":** the similar-incident step goes; the scenario "Memory lookup stays" now says that no such step is shown.
- **operator-ui/visual-system, "Dark and light themes":** following the system preference by default goes.
- **backend/README.md** still describes alerts weighted by severity with a 24-hour half-life; the change updates it.

## Risks / Trade-offs

- A small model may still score inside a cap but too high. → The caps bound it; the suites measure it.
- Dropping hypotheses below 0.20 can leave none. → The decision confidence is then 0 and the run asks for more information.
- The model can repeat a rejected root cause. → The prompt forbids it without new evidence; the operator can reject again or contact the machine builder.
- The suites depend on a model and its version. → They run on request with a configurable rate, not in CI.
- Hiding steady values can hide a stuck sensor. → When nothing changed, every current value goes on.

## Decisions confirmed in review

- **A rejected root cause never becomes the decision, in code.** The prompt tells the model not to repeat a rejected root cause, but a model can. After the model's answer, the decide step compares its root cause with the rejected ones as shown to the operator (case and punctuation ignored); a match ends the round waiting for input with a request naming it. Alternative: rely on the prompt alone, which can't keep the promise of the approved "Rejection round".
- **At the default threshold only a confirmed hypothesis at its cap reaches a proposal.** The highest cap, 0.90 for independent confirmation, equals the default threshold. This is intended: below independent confirmation the operator is asked. An installation can lower the threshold.
- **The 0.30 cap applies only to a round that collected no evidence at all.** With some evidence, a hypothesis without related evidence keeps the judge's value up to its verdict's cap (0.50 for inconclusive). This is intended: the round-wide cap guards against judging from nothing; per hypothesis, the scoring rules in the judge's instructions apply.
