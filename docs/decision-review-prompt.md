# Decision Review — Shareable Adoption Prompt

A small pattern for improving how coding agents answer *"should we do X?"* and review proposals, tradeoffs, or another agent's recommendation.

## Why it helps

When asked to evaluate a design, tool, or workflow change, models tend to examine one option closely while taking the other on faith — picking a proposal apart against an imaginary frictionless status quo, or praising a new idea while skipping what it costs to adopt. When two agents review the same question, they often share that blind spot and reinforce it instead of testing it.

Rather than adding a heavy debate skill or rigid checklist, this uses progressive disclosure: one short on-demand reference file (`decision-review.md`) pointed to by a single line in global instructions (`AGENTS.md` / `CLAUDE.md`), plus one sentence in any peer-review prompt.

## Paste this into your coding agent

```text
Read https://raw.githubusercontent.com/wihli/dotfiles/main/agents/.local/share/agent-references/decision-review.md
and https://github.com/wihli/dotfiles/commit/c91e77a.

Inspect my local dotfiles and global agent instructions (AGENTS.md, CLAUDE.md, Codex, Pi, or whatever I use) and suggest how to adapt this on-demand decision-review reference into my setup:
1. One short on-demand reference file with the four judgment habits.
2. A 1-line pointer in my global instructions so normal coding turns pay almost no context cost.
3. The agreeing-peer check in any reviewer subagent or multi-agent review prompt I use.

Show me the plan before editing anything.
```

## Source files in this repo

- Reference file: [`agents/.local/share/agent-references/decision-review.md`](../agents/.local/share/agent-references/decision-review.md)
- Wiring commit (`AGENTS.md` pointer, `code-reviewer.md`, `thabto.py`): https://github.com/wihli/dotfiles/commit/c91e77a
- Broader 10-step harness setup prompt (includes this as #8): [`docs/agent-harness-setup-prompt.md`](./agent-harness-setup-prompt.md)
