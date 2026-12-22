# Code review

This reference owns the procedure and finding requirements for ordinary and delegated code reviews. Scope the work to the requested change and the questions that can affect its assessment.

## Establish scope and expectations

Identify the checkout, base, and head or uncommitted diff being reviewed. If the request leaves scope unclear, inspect the available changes and state the scope chosen. Recheck the current patch before delivering findings.

Read the enclosing code and relevant callers or consumers, especially when a signature, schema, default, or shared lifecycle changes. When removing, renaming, or retiring an artifact, search the live codebase for remaining references to its identifier, human-facing display name, and kept companion files, and read any active repo-local review configs or domain skills at `HEAD`. Establish the intended outcome and relevant organizational constraints before judging consequential behavior or test coverage. Use an applicable context skill, such as `code-context`, when available; otherwise follow the relevant decisions, tickets, and callers directly. Separate accepted requirements from proposals and inference.

For independent review, give the reviewer the original problem, the motivating example, and any explicit scope limits. Leave out the author's rationale and earlier verdicts so the reviewer can assess the solution independently.

Before opening a PR or recommending readiness, try to find one realistic case where every test passes and the user still encounters the original problem. Check nearby paths that can produce the same outcome, including ones the patch deliberately leaves unchanged. A test that preserves an exclusion proves what the code does. Check the request or intended behavior to decide whether that exclusion is justified.

Respect explicit scope limits. If an uncovered case matters to the requested outcome, explain how to reproduce it and why it belongs in scope. If intent is unclear, raise a focused question and continue the supported checks.

Consider what an experienced maintainer might know that the diff leaves out. When history could change the assessment, start with a few commit subjects or PR summaries around the behavior, including related components outside the diff. Follow promising leads into decisions or narrow patches and check whether the rationale still holds. Stop when further reading is unlikely to change the review. A coordinator can delegate a costly investigation and ask for just the evidence that matters.

## Focus the review

Choose passes that match the changed behavior:

- Error and boundary paths, including partial failure and retries.
- Resource ownership, concurrency, cleanup, and idempotency.
- Authorization, secret exposure, and untrusted inputs.
- Compatibility across callers, schemas, migrations, and rollout order.
- Tests that exercise the actual trigger and observable outcome.
- Simpler existing mechanisms, when a concrete alternative improves the result.

For infra changes, read the matching sections of `~/.local/share/agent-references/review-checklists.md` when available. Its repository-specific accepted patterns and failure classes apply only in their stated scope.

## Verify each finding

Before reporting a finding:

1. Re-read the cited lines on the current patch, including the enclosing code. Quote the relevant source.
2. Name a concrete input or state and the incorrect outcome it causes. For a security finding, also name the unsafe operation and the security condition it violates; step 3 then confirms no current guard breaks that chain.
3. Check for counter-evidence in guards, callers, tests, dependency behavior, and operational reality. Before rating a runtime condition (such as a race window, missing telemetry, rollout overlap, or trigger frequency) as High, Medium, or blocking, check how often and how that path actually runs — via prior rollout PRs, runbooks/docs, or live telemetry when available — and downgrade or drop findings that only trigger under rare, manually supervised, or previously accepted conditions. State what was checked.
4. Confirm against the base behavior that this change introduces, activates, or worsens the failure mode before making a finding blocking; report pre-existing issues or sibling-PR conflicts as non-blocking context.

Drop a candidate that does not meet these requirements. If an important concern remains unresolved, label it as a question and name the evidence needed. Agreement between reviewers helps prioritize investigation; it does not establish correctness.

Settle conditions that the current session can check before delivering them to Eric. A delegated review's access gap does not establish that the coordinator lacks access.

## Report the result

Lead with the change's effect and assessment. For consequential reviews, explain the expectations that guided the checks and cite their sources. Order findings by consequence:

| Severity | Consequence |
| --- | --- |
| Blocker | Data loss, security failure, outage, or broken deployment |
| High | A real defect on a plausible path |
| Medium | A material risk that needs a decision |
| Low | A discretionary improvement with a concrete benefit |
| Info | Context that helps the reviewer |

Each finding includes severity, path and line, source quote, failure scenario, counter-evidence checked, and a concise proposed correction. Zero findings is valid; say what was checked. Omit linter-owned style issues, speculative performance claims without a named path, and diff narration.

Distinguish source inspection, tests, plans, deployed behavior, and unverified assumptions. For consequential concerns that remain unresolved, recommend a targeted additional check or review with exact files and questions. Keep approval, publication, and production actions within the user's existing authorization.
