# Design and proposal review

This reference owns the standard of proof for evaluating architecture specs, RFCs, and workflow proposals. Scope the review to the decision at hand and verify empirical claims against the live repository and available telemetry when accessible.

## Standard of proof for kill or blocker objections

An objection can carry a `kill` or `blocker` verdict only after three checks; otherwise report it as a constraint or an open question:

1. **Same-clock baseline & replay:** Pick the concrete case doing the most work in your verdict. Starting from the same trigger event, trace what happens on one shared wall clock under (a) observed status quo (retries, delays, escape hatches), (b) the proposal, and (c) the smallest credible alternative, until the affected user sees the outcome. Cite local evidence for the sequence; label any unmeasured timing as an `assumed baseline` and name the measurement that would verify it.
2. **Assumption flip:** Change the single assumption most likely to reverse your verdict and state what follows under each branch.
3. **Cheapest repair:** State the smallest change to the proposal that answers the objection while preserving its useful behavior, and how you would check it. An objection supports `kill` only if the proposal still loses after that repair.

## Reporting

State what holds up, rank concrete objections or constraints, show the three checks above for any kill/blocker call, and distinguish verified source/telemetry facts from unmeasured assumptions.
