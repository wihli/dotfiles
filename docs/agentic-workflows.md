# Agentic Workflows Overview

A map of the active, daily-driver agentic workflows, skills, extensions, and
patterns used across Pi, Claude Code, and Codex CLI.

Everything listed here is actively used in day-to-day work. Low-level harness
tuning (context-window compaction, per-model-tier prompt profiles, sparse
time-gap anchors, spinning-loop guards, and approval boundaries) has its own
interactive setup prompt in [`agent-harness-setup-prompt.md`](./agent-harness-setup-prompt.md).

---

## Part 1: What Lives in This Public Repo

### Global instructions & on-demand references
- **[`agents/.config/AGENTS.md`](../agents/.config/AGENTS.md)** — Single slim
  source of truth installed for Claude Code, Codex, and Pi. Separates four
  non-negotiable hard boundaries (no unapproved infra/prod mutations, no
  unapproved external posts/pings, no secret leaks, honest evidence) from soft
  working defaults (clear self-contained answers, no unnecessary "Continue?" pauses,
  cost-aware delegation, pre-push cross-model diff review).
- **[`agents/.config/agent-model-prompts/`](../agents/.config/agent-model-prompts/)**
  — Glob-mapped per-tier guidance (`fast`, `balanced`, `frontier`) injected
  automatically at session start and on model switch.
- **[`agents/.local/share/agent-references/`](../agents/.local/share/agent-references/)**
  — Loaded on demand instead of every turn:
  - `code-review.md` — Scoped, live-checkout review procedure and severity/evidence rules.
  - `decision-review.md` — Judgment habits for recommending for or against a design, proposal, tradeoff, tool, or workflow change (compare real with real, test what would flip the call, try the smallest fix before rejecting, stress-test agreement).
  - `writing.md` — Reader-first structure and tone defaults for PRs, chat, issues, and docs.
  - `typography.md` — Visual hierarchy and readability rules for documents and HTML.

### Skills (`skills/.local/share/skills/`)
- **[`thabto`](../skills/.local/share/skills/thabto/SKILL.md)** (*Two Heads Are Better Than One*) —
  Runs independent Claude and Codex attempts in isolated git worktrees, followed
  by mutual peer review (when a reviewer agrees with a peer's main conclusion,
  it first tests the strongest reason they might both be wrong against the
  sources), revision, and synthesis. Used for high-stakes investigations,
  reviews, and design decisions.
- **[`walkthrough`](../skills/.local/share/skills/walkthrough/SKILL.md)** —
  Explains a PR, bug, codebase, or topic from zero context in 1–2 sentence beats
  (`Say "proceed" or ask a question`) instead of walls of text, holding off on
  decisions or drafts until shared understanding is built.
- **[`prompt-search`](../skills/.local/share/skills/prompt-search/SKILL.md)** —
  Searches prior local Claude Code, Codex CLI, and Pi conversation transcripts
  and prompt logs chronologically to find past decisions, investigations, or
  commands.

### Subagents (`subagents/.local/share/subagents/`)
- **[`code-reviewer.md`](../subagents/.local/share/subagents/code-reviewer.md)** —
  Read-only isolated code reviewer used for pre-push cross-model diff reviews
  and scoped PR/branch checks against a live checkout.

### Cross-harness hooks & Pi extensions
Shared hooks live in [`bin/.local/bin/`](../bin/.local/bin/) (wired into
[`claude/.claude/settings.json`](../claude/.claude/settings.json) and
[`codex/.codex/hooks.json`](../codex/.codex/hooks.json)); native Pi extensions
live in [`pi/.pi/agent/extensions/`](../pi/.pi/agent/extensions/):

- **`model-prompt`** (`agent-model-prompt` / `model-prompt.ts`) — Injects the
  active model tier's short guidance profile on session start and model switch.
- **`time-check`** (`agent-time-check` / `time-check.ts`) — Emits sparse local
  time anchors on session start, >=1h gaps (or day change), and a staleness note
  after >=6h away.
- **`spin-guard`** (`agent-spin-guard` / `spin-guard.ts`) — Nudges the agent to
  pause and change strategy after consecutive failing tool calls.
- **`background-agent`** (`pi/.pi/agent/extensions/background-agent/`) — Starts
  headless background Pi workers from an active chat so longer tasks run while
  the conversation continues, returning a report to the parent chat (with
  `list`, `stop`, and interactive tmux `takeover`).
- **`subdir-context.ts`** — Lazily appends nested `AGENTS.md` / `CLAUDE.md`
  files (with `@include.md` support) when a monorepo session reads or edits
  files below the starting directory.
- **`web-search.ts`** — Gives Pi live web search by delegating read-only
  lookups to local Codex (`codex exec`) with automatic fallback to Claude
  (`claude -p`), or both in parallel.

### CLI utilities (`bin/.local/bin/`)
- **`auth-check`** — One-shot authentication preflight across common developer
  CLIs before starting an agent session.
- **`how`** — Quick fuzzy lookup over local markdown cheatsheets.
- **`mdclip`** — Copies markdown to the clipboard as rich text for pasting into
  docs or chat.

---

## Part 2: High-Leverage Workflow Patterns (Shareable Adoption Prompt)

Beyond the concrete files in this repo, several higher-level workflow patterns
pair well with coding agents because they depend on each person's own stack
(git host, chat, issue tracker, calendar, CI, and terminal setup).

Copy and paste the prompt below into your coding agent to evaluate and build
your own versions tailored to your tools:

```markdown
I want to build or adopt a set of high-leverage personal agentic workflows on
top of my coding-agent setup (Claude Code, Codex CLI, Pi, OpenCode, etc.).

Before creating anything, please:
1. Ask me which tools I use day to day (git host, chat, issue tracker, email/
   docs/calendar, CI, observability, terminal multiplexer, OS) and inspect my
   existing agent config and dotfiles layout.
2. Walk through the patterns below, recommend which 2–3 will give me the biggest
   daily leverage first, and ask which ones I want to build.
3. Implement only the ones I pick, keeping private/work details cleanly
   separated from anything I might publish publicly, and keeping external
   writes/posts strictly gated behind my explicit approval.

---

### 1. Unified multi-source Work Inbox + terminal window spawner
- **Problem:** Work arrives across PR review requests, own PRs, chat DMs/
  threads, email, doc comments, calendar, issues, and daily notes. Checking
  each app creates constant context switching, while handling everything inside
  one long chat bloats context.
- **Pattern:**
  - Build a local aggregator CLI + agent tool that pulls open items from my
    sources (with per-source TTL caches), merges manual pinned items, and ranks
    them into a numbered list (`#1`, `#2`, ...) with deterministic urgency
    buckets plus optional cheap-model ranking.
  - Support two triage primitives:
    - **Dismiss at current timestamp/state:** clears a DM, thread, or PR until
      genuinely new activity arrives (so future messages still resurface).
    - **Flexible snooze:** defer by relative duration or natural time (`2h`,
      `tomorrow`, `monday`, ISO date).
  - Route work by complexity: handle quick summaries, reply drafts, or trivial
    checks inline in the inbox chat; for multi-step work (deep PR reviews, CI/
    conflict fixes, ticket implementation), automatically spawn a new
    tmux/terminal window running an agent pre-seeded with the item's full
    context and a read-only starter prompt.

### 2. Scheduled background watchers (PR pre-review, follow-ups, rollouts)
- **Problem:** Polling PR queues, waiting for CI/deploys, or noticing when
  someone is waiting on a reply wastes attention.
- **Pattern:**
  - Run lightweight scheduled local jobs (e.g., `launchd` on macOS or `systemd`
    timers on Linux) that store JSON state under `$XDG_STATE_HOME` rather than
    spamming desktop notifications:
    - **PR pre-review loop:** watches incoming review requests, runs a
      read-only review against a live checkout once per head SHA, and saves the
      briefing locally so it is ready before I open the PR.
    - **Follow-up / SLA tracker:** watches threads and PRs where someone is
      waiting on a reply and flags staleness.
    - **Rollout watcher:** tracks merged changes through CI, deploy, and
      post-deploy health checks, surfacing only stalls or anomalies.
  - Feed those local state files into the Work Inbox so everything shows up in
    one place.

### 3. Pre-draft voice nudge + continuous style-feedback loop
- **Problem:** Agents default to generic corporate prose, and repeating the same
  tone or formatting corrections in every session gets old fast.
- **Pattern:**
  - Keep a short on-demand writing guide plus a small curated file of real
    examples of my own messages/comments.
  - Add a lightweight PreToolUse hook / extension that detects when the agent
    is about to draft or post human-facing text (PR descriptions, review
    comments, chat replies, issue updates) and injects a one-line nudge to read
    my writing guide and examples first.
  - Add a tiny style-feedback skill: whenever I correct an agent's tone,
    wording, structure, or formatting in chat, the agent logs the before/after
    rule into a durable style-feedback file so I can periodically fold
    recurring preferences into my writing guide.

### 4. "Why does this exist?" provenance skill
- **Problem:** Agents reviewing or editing unfamiliar code often flag
  intentional tradeoffs as bugs or break subtle invariants because they only
  read the current diff.
- **Pattern:**
  - Create a focused provenance skill that tells the agent — before judging a
    consequential PR or changing non-obvious code/infra — to trace historical
    intent: git blame/log, linked PRs and issues, docs, and relevant threads.
  - Require the agent to separate verified accepted decisions from proposals or
    assumptions before making a recommendation.

### 5. Thin CLI-wrapper skills over heavy MCP servers
- **Problem:** Large MCP tool schemas eat thousands of prompt tokens on every
  turn and often expose clunky abstractions for tools that already have great
  CLIs.
- **Pattern:**
  - Where a solid authenticated CLI exists (GitHub, CI, issue tracker, chat,
    observability, cloud workspace), keep the tool out of always-loaded MCP
    schemas and write a compact skill (1–2 line frontmatter description + short
    command cookbook and safety guardrails) that loads only when needed.
  - Reserve MCP servers for tools with no good CLI or where deferred tool
    discovery keeps baseline token overhead near zero.

### 6. Lightweight cross-repo knowledge hub
- **Problem:** Work spans multiple repositories, docs, and threads, but stuffing
  project history into global `AGENTS.md` bloats every session.
- **Pattern:**
  - Maintain one small personal markdown repository (outside code repos) as a
    cross-project hub with:
    - `projects.md` — repo paths, status, and repo-specific quirks.
    - `context/recent-work.md` — active threads and handoffs.
    - `context/index.md` — catalog of durable design/investigation notes.
    - `context/log.md` — append-only work ledger with weekly rollups.
  - Point global `AGENTS.md` to this hub with a single line so any agent in any
    repo can pull cross-project context on demand.

### 7. Local session-log token cost & ROI tracking
- **Problem:** Without visibility into local spend, it is easy to burn tokens on
  runaway loops, oversized contexts, or expensive models for routine tasks.
- **Pattern:**
  - Build a read-only local analyzer over agent session transcripts (Claude
    Code, Codex, Pi) that estimates token cost by model, repo, and workflow
    (e.g. last 24h / 7d / 30d), plus prompt-cache hit rates and high-context
    outliers.
  - Optionally pair it with an ROI view that compares spend against merged PRs,
    reviews completed, and issues closed over the same window.

### 8. Public/private two-repo dotfiles overlay + pre-push privacy guard
- **Problem:** Keeping shareable agent setups public while keeping work-only
  config, permissions, and context private is error-prone if everything lives
  in one repo.
- **Pattern:**
  - Split dotfiles into a public base repo and a private overlay repo managed
    by one idempotent installer (public stowed first, private overlaid second,
    JSON hooks/settings merged rather than forked).
  - Have the installer point the public repo's `core.hooksPath` to a `pre-push`
    hook in the private overlay that reviews outgoing commits for sensitive or
    work-specific details before allowing a push to the public remote.

### 9. Decision-review habits (fair comparisons & anti-echo-chamber)
- **Problem:** When asked "should we do X?" or asked to review a proposal,
  agents tend to examine one option closely while taking the other on faith —
  picking a proposal apart against an idealized status quo, or praising a new
  idea while ignoring what it costs to adopt. When two models share that blind
  spot in peer review, agreement just reinforces it.
- **Pattern:**
  - Keep a short on-demand reference file (`decision-review.md`) pointed to by
    one line in global `AGENTS.md` (with the core rule right in the pointer:
    *compare against how things actually work today, not how they're supposed
    to*) so normal coding turns pay almost no token cost.
  - Name four concrete judgment moves as habits scaled to the stakes — not a
    mandatory checklist:
    1. **Compare real with real:** walk the concrete case the call leans on
       most through today (including waiting, manual workarounds, and failures
       people stopped noticing) vs. the proposal, crediting what today does
       well.
    2. **Find what would change your mind:** test another plausible value for
       the key assumption, or make the call conditional on it with the check
       that would settle it.
    3. **Try to fix it before rejecting it:** when one detail sinks a useful
       idea, find the smallest fix that keeps the benefit; reject only if it
       still loses with its best fix.
    4. **When you agree, look harder:** before agreeing with another reviewer
       or model, test the strongest reason you might both be wrong against the
       evidence.
  - Report only the reasoning that moved the answer (avoiding checklist
    theater), and add move 4 as one sentence in any multi-agent peer-review
    prompt.

---

Start by asking about my daily tools and inspecting my current setup, then
recommend which patterns to start with.
```
