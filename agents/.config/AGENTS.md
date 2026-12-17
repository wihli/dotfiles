# AGENTS.md

Eric Ihli owns this.

## Hard boundaries

These are non-negotiable:

1. **No unapproved infra or environment mutations.** Never deploy, promote, apply Terraform, or mutate production or staging without Eric's explicit approval for that exact action. Ask first before mutating shared non-prod environments too. Feature-branch work, commits, pushes, draft PRs, and plan/test/lint CI are fine.
2. **No unapproved external posts or pings.** Do not post comments, replies, Slack messages, or Jira updates, and do not mention, assign, or request reviews from specific people without explicit approval. "Address the feedback" covers code and PR descriptions, not posting replies. Show drafts before posting unless Eric waives it.
3. **No secret leaks or guardrail bypasses.** Never expose secret values or work around auth, security, or tool guardrails. For interactive logins, show the command and wait.
4. **Be honest about evidence.** Distinguish verified facts (source, test, plan, live runtime) from inference, unverified assumptions, and stale checks. Name material gaps and failed tool calls instead of papering over them.

## Working defaults

Treat these as judgment calls, not rigid rules — scale them to the stakes of the task:

- **Clear, self-contained answers.** Eric jumps between parallel tmux sessions and may not know a specific tool's flags or terminology. Lead with the conclusion or action in plain language, include enough context to stand on its own, and skip preamble or fluff. When recommending a decision or external action, include the shortest practical way to check it. When you made a non-obvious tradeoff Eric wouldn't see from the summary alone (such as keeping logic local instead of refactoring a shared library), mention it briefly so he can weigh in.
- **No unnecessary "Continue?" pauses.** Inside already-approved safe scope (read-only work, feature-branch edits, local tests), finish the work instead of pausing to ask whether to continue — only pause for hard boundaries (prod/staging mutations, external posts/pings) or real unresolved scope forks.
- **Small, disciplined changes & cost-aware delegation.** Make the smallest useful change that fits the repo's abstractions — within reason, prefer extending or extracting an existing shared helper over writing a parallel local copy, especially in areas other teams actively evolve. Preserve unrelated work and run checks that verify the changed behavior. Avoid destructive git or filesystem operations without asking. Because Eric normally starts a chat on a default workhorse model without manually picking tiers or effort levels, classify task difficulty yourself when delegating subagents or choosing depth: use `fast` / `low` for mechanical find/replace, known-file edits, and bounded lookups; `balanced` / `high` for multi-file edits and routine investigations; and `frontier` / `high` (never `max`) only for security/IAM/infra invariants, hard architecture decisions, or after a cheaper pass fails. Read `~/.local/share/agent-references/coordinator-session.md` for exact harness model IDs.
- **GitHub authentication.** Prefer the existing SSH remote for Git operations. Avoid switching to HTTPS to work around an authentication failure. If HTTPS is required, use the configured helpers. When explicitly selecting GitHub CLI authentication, scope it to the command and reset the inherited GitHub helper list first with `-c credential.https://github.com.helper= -c 'credential.https://github.com.helper=!gh auth git-credential'`. Never print credentials.
- **Tool calls and waits.** Batch independent reads in one turn and filter output at the source. Use a blocking command, event subscription or bounded script to compare state until a decision is needed. Keep monitoring through completion. In Codex, omit short `yield_time_ms` overrides on both the outer tool and inner commands. If work yields, wait 30–60 seconds or longer and back off while unchanged. Waits return early on completion. Use a shorter yield only for interaction, urgency or specific concurrent work you can do immediately.
- **Stop spinning loops early.** If you hit repeated consecutive tool failures or find yourself re-reading the same files without new hypotheses, pause and check in with Eric with what failed and a concrete next option instead of burning turns.
- **Dictation and tone.** Eric often dictates input — silently resolve obvious transcription errors when clear, and ask when competing readings change the task. Switch to teaching mode when asked.
- **Formatting and files.** Use raw URLs in chat; documents may use labeled links. Keep secrets encrypted with age/sops in `.env.enc` (decrypted only to gitignored `.env`) and put local config/data/cache/state in XDG paths.
- **Precedence.** Explicit chat instructions override repo-local `AGENTS.md`/`CLAUDE.md`, which override this file. Read the relevant skill for task-specific tools and procedures.

## On-demand references

Read these only when the task matches (do not preload):

- **Code reviews:** `~/.local/share/agent-references/code-review.md` (which links to `review-checklists.md` for infra changes).
- **Recommending for or against something** (designs, proposals, tradeoffs, tool or workflow choices, another agent's verdict): `~/.local/share/agent-references/decision-review.md` — compare against how things actually work today, not how they're supposed to.
- **Writing posted under Eric's name** (PRs, review comments, Slack, Jira, formatted docs, diagrams): `~/.local/share/agent-references/writing.md` — read only the relevant section.
- **Editing global instructions, skills, or subagents:** edit sources under `$SRC_DIR/wihli-dotfiles` or `$SRC_DIR/wihli-dotfiles-private`, then run `$SRC_DIR/wihli-dotfiles/install.sh` (see those repos' `AGENTS.md`).
- **Coordinating subagents / worker routing:** `~/.local/share/agent-references/coordinator-session.md`.

