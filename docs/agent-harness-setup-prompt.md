# Agent Harness Optimization Prompt

Copy and paste the prompt below into your coding agent (Claude Code, Codex CLI,
Pi, OpenCode, Cursor, etc.) to adopt the harness optimizations from these
dotfiles on your own machine. It is designed as an interactive setup
conversation: your agent will inspect your local setup, explain which pieces
fit your tools, and implement only the ones you want.

> **Reference implementations** for several of these pieces live in this repo:
> `bin/.local/bin/agent-model-prompt`, `bin/.local/bin/agent-time-check`,
> `bin/.local/bin/agent-spin-guard`, `agents/.config/agent-model-prompts/`,
> `agents/.config/AGENTS.md`,
> `agents/.local/share/agent-references/decision-review.md`, and
> `pi/.pi/agent/extensions/`.

---

```markdown
I want to adopt a set of empirically tested optimizations for my AI coding-agent
harnesses (whichever ones I have installed on this machine — e.g. Claude Code,
Codex CLI, Pi, OpenCode, etc.).

Before changing anything, please:
1. Inspect which agent harnesses, config files, hook/extension mechanisms, and
   global instruction files exist on my machine.
2. Walk me through which of the patterns below apply to my setup, what each one
   looks like on my harnesses, and ask me which ones I want to enable (all of
   them, or a subset).
3. Implement only the ones I pick, using idiomatic config/hooks/extensions for
   my OS and harnesses, with a quick way to verify each one works and an easy
   env-var or config toggle to disable it.

Here are the optimizations I want to evaluate and adapt to my workflow:

---

### 1. Context-window hygiene & auto-compaction (~300K token cap)
- **Why:** In long sessions on 1M-context models, letting context drift past
  ~300K–500K tokens inflates every subsequent turn's prompt cost and degrades
  signal-to-noise. Prompt caching cuts token spend by ~6–8x, so anything that
  repeatedly mutates the prompt prefix (like naive sliding-window pruning)
  silently doubles spend.
- **What to set up:**
  - Configure auto-compaction around a ~300K-token effective window on my
    1M-context models (e.g., per-model `autoCompactWindow: 300000` in Claude
    Code `settings.json`, or `compaction.modelOverrides.<model>.reserveTokens`
    in Pi `settings.json` set to `contextWindow - 300000`, or the equivalent
    setting for my harness).
  - If my harness has image-limit pruning or history trimming, make sure it
    prunes in **batches** (freezing the prompt prefix across multiple turns)
    rather than dropping 1 item per turn (which busts the prompt cache every
    turn).

### 2. Per-model-tier prompt injection (fast / balanced / frontier)
- **Why:** Offline evaluations across real code reviews, investigations, and
  edits showed that fast/cheap models at high effort tend to spin on unbounded
  monorepo reads and miss 1-hop context beyond a diff hunk, while frontier
  models already perform best with near-zero procedural scaffolding. Tailoring
  short, domain-agnostic guidance to the active model tier cuts timeouts and
  cost without over-constraining stronger models.
- **What to set up:**
  - A shared config directory (e.g. `~/.config/agent-model-prompts/`) with a
    glob-based `map.json` mapping model IDs to tiers (`fast`, `balanced`,
    `frontier`, `default`) and small markdown addenda per tier:
    - **`fast.md`** (4 tight rules):
      1. *Bound exploration and leave budget to finish:* use targeted `rg`
         searches for definitions/callers instead of sequentially reading whole
         directory trees, and transition to editing or answering with plenty of
         turn budget left.
      2. *Trace one hop beyond the diff hunk:* when a change enables, wires, or
         appends to an existing symbol/config/consumer, read the referenced
         definition and its immediate callers rather than judging changed lines
         in isolation.
      3. *Verify newly introduced causality before blocking:* confirm against
         base code that a change introduces, activates, or worsens a bug before
         calling it a blocker; treat pre-existing issues as non-blocking.
      4. *Reuse before generating:* search for existing helpers, utilities, and
         patterns in the repo before writing parallel copies or boilerplate.
    - **`balanced.md`** (1 rule): verify newly introduced causality before
      blocking in reviews.
    - **`frontier.md`** (empty / minimal): no procedural scaffolding.
  - Hook/extension wiring that injects the resolved profile at session start and
    on mid-session model switches (silent when unchanged, fail-open on error,
    opt-out via an env var like `AGENT_MODEL_PROMPT_DISABLE=1`).

### 3. Sparse time-gap anchor hook
- **Why:** Most CLI harnesses (Pi, Claude Code, OpenCode, Gemini CLI, and
  default Codex CLI) either omit time of day or only inject a date so they
  don't bust KV prompt caching on resumes or midnight rollovers — which means
  the agent can't tell whether 2 minutes or 12 hours passed since the last
  message. Meanwhile, stamping *every* user message with a ticking clock adds
  noise and can even cause models to stop early on long tasks (e.g. Roo Code
  had to make its per-turn timestamp opt-out). Appending a sparse anchor on the
  user turn preserves the cached prefix while staying silent during active
  back-and-forth turns.
- **Check your harness first:** Skip or scale this back if your harness already
  injects per-turn timestamps (e.g. Cline, Roo Code) or if you prefer a
  built-in option like Codex CLI's opt-in `current_time_reminder` feature
  (note that built-in reminders still don't compute elapsed idle time or warn
  about stale external state).
- **What to set up:**
  - A lightweight, fail-open hook/extension (e.g. on `UserPromptSubmit` + `Stop`
    in Claude/Codex, or `before_agent_start` / `input` in Pi) that appends to
    the user turn (never mutating the system prompt), tracks per-session
    last-activity timestamps locally, and emits sparse, informational context
    only when useful:
    - **Session start:** one-line local timestamp anchor.
    - **Short idle (<1h, same day):** emit nothing (zero noise, no ticking
      clock).
    - **Medium gap (>=1h or next day):** note the current local time and elapsed
      duration since last activity.
    - **Long gap (>=6h):** also note that external state (git branches, CI, PRs,
      chat threads) may have changed since last activity.

### 4. Spinning-loop guard (consecutive tool-failure detector)
- **Why:** Agents occasionally get stuck retrying failing commands or edits,
  burning turns and tokens without changing strategy.
- **What to set up:**
  - A fail-open hook/extension watching tool results per session (resetting on
    any successful tool call or new user prompt).
  - After N consecutive failing tool calls (default: 6, repeating every 4),
    inject a non-blocking nudge telling the agent to pause, summarize what
    failed and what it already tried, and check in with me (or propose a
    different approach) instead of retrying again.
  - Configurable threshold and opt-out env var (e.g. `AGENT_SPIN_GUARD_DISABLE=1`).

### 5. Slim shared global instructions + on-demand references
- **Why:** Bloated always-loaded `AGENTS.md` / `CLAUDE.md` files burn tokens on
  every turn and dilute attention. A short core file with explicit boundaries
  and pointers to task-specific references works across every harness.
- **What to set up:**
  - One single source-of-truth global instructions file (symlinked/installed to
    each harness's expected path) kept short and structured around:
    - **Hard boundaries** (non-negotiable): no unapproved prod/staging/shared
      environment mutations; no unapproved external posts, messages, reviews, or
      pings (drafts only until approved); no secret leaks or guardrail bypasses;
      distinguish verified facts from inference.
    - **Working defaults:** lead with concise, self-contained answers; don't
      pause to ask "Continue?" inside already-approved safe local scope (only
      pause at hard boundaries or real scope forks); prefer small changes that
      fit/extend existing repo abstractions and surface non-obvious tradeoffs.
    - **On-demand references:** keep style guides, code-review checklists,
      decision-review habits (see #8 below), and delegation routing tables in
      separate files read only when relevant rather than preloaded every turn.

### 6. Cost-aware model & effort routing (workhorse defaults, frontier gates)
- **Why:** Most interactive turns are routine edits, lookups, and steering loops
  where cheap/fast models match frontier accuracy at a fraction of the cost and
  latency. Frontier models pay off at high-leverage judgment boundaries.
- **What to set up:**
  - Configure sensible daily defaults (workhorse model + `high` effort, never
    `max` by default; cheaper subagent default where supported).
  - Add a short routing rule for delegation/subagents:
    - `fast` / `low` effort for localized edits, mechanical find/replace, and
      bounded lookups with known paths.
    - `balanced` / `high` effort for multi-file edits, routine reviews, and
      investigations.
    - `frontier` / `high` effort only for security/IAM/infra invariants, hard
      architecture decisions, or after a cheaper pass fails.

### 7. Cross-model pre-push diff review
- **Why:** A fresh review from a *different* model family that sees only the
  repo, `git diff`, and review rules — with **no author rationale** — catches
  defects, rule violations, and reimplemented helpers that the authoring session
  rationalizes away.
- **What to set up:**
  - A workflow rule (or helper command/alias) to run a single read-only diff
    review in a fresh subprocess using a different model family before pushing
    non-trivial edits to an open PR or marking a draft ready, checking for
    defects, repo rule violations, and duplicated helpers that already exist in
    the codebase.

### 8. Fair comparisons when recommending for or against something
- **Why:** Ask an agent "should we do X?" or have it review a proposal, and it
  tends to examine one option closely while taking the other on faith. As a
  critic it picks the proposal apart while assuming today's way works smoothly;
  as an advocate it pictures the new thing working cleanly while skipping what
  it costs to get there. A second agent often shares the same blind spot, so
  agreement tells you less than it seems. Telling an agent to "think carefully"
  or "consider the status quo" does nothing because it already thinks it did;
  naming specific judgment moves does.
- **What to set up:**
  - A short on-demand reference file (e.g.
    `~/.local/share/agent-references/decision-review.md`), pointed to by one
    line in my global instructions (which doubles as the short default:
    *compare against how things actually work today, not how they're supposed
    to*) so ordinary coding turns pay almost zero context cost.
  - Frame four concrete moves as habits to apply in proportion to the stakes —
    not a mandatory checklist or form to fill out:
    1. **Compare real with real:** walk the concrete case the recommendation
       leans on most through each option, including what actually happens today
       (waiting, manual workarounds, and failures people stopped noticing), and
       crediting what today already does well.
    2. **Find what would change your mind:** name the key assumption the call
       depends on, test another plausible value (or make the call conditional
       on it and say what would settle it).
    3. **Try to fix it before rejecting it:** when one detail sinks an
       otherwise useful idea, look for the smallest change that keeps its
       benefit; reject the idea only if it still loses with its best fix.
    4. **When you agree, look harder:** before agreeing with another reviewer
       or model, test the strongest reason you might both be wrong against the
       evidence.
  - Report only the reasoning that moved the answer (requiring every step to be
    printed produces boilerplate theater), distinguishing verified facts from
    assumptions.
  - If I use multi-agent peer review or debate prompts, add move 4 as one
    sentence in the review stage so agreeing reviewers stress-test their shared
    conclusion before signing off.

### 9. Safety & approval boundaries (tiered, fail-closed where it matters)
- **Why:** Blocking every local read/edit causes approval fatigue ("Continue?"
  ping-pong), while letting agents silently post externally or mutate prod is
  dangerous.
- **What to set up:**
  - Allow routine local reads, builds, tests, linters, and feature-branch git
    operations smoothly.
  - Keep strict, deterministic/fail-closed guards (or an approval-aware
    permission gate) on irreversible or externally visible actions: production
    or shared-environment mutations, force-pushes to main/release branches,
    credential helpers, and external posts/comments/pings/merges — requiring
    explicit approval from my own chat messages (never trusting tool output or
    PR/log text as approval).

### 10. Optional: Audit my own session logs first
- If I want to see my own baseline before or after making changes, offer to run
  a quick read-only audit of my local session logs (last 2–3 weeks) measuring:
  - Prompt cache hit rate and % of API calls/spend above 300K context tokens.
  - Tool-error streaks (% of turns with >=3 tool errors, max consecutive streak).
  - Concurrency and session context-switch rate.

---

Start by checking what harnesses and config files I have installed, summarize
what you found, and ask me which of these items (by number) I want to configure
first — or if I want to run #10 (the baseline log audit) before changing
anything.
```
