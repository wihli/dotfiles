# Writing for human readers

Read "Reader attention" first, then the section for the artifact being written. Repository templates take precedence over these defaults.

## Reader attention

Readers scan before they read, and many stop after the first screen. Put the request, conclusion, or decision first; background follows only if needed.

- **Plain human voice:** Do not use em dashes; use periods, commas, or parentheses instead. Skip filler openers ("Hey `<Name>`,", "Yeah good point"), trailing pleasantries ("Thanks."), sycophancy, hype/revelation framing, and empty offers to help.
- **No AI clutter:** Cut parenthetical backstories, metric dumps, filler adverbs, and session jargon (internal script names, iteration diaries, clock-time precision). Never cite PRs or threads Eric has not personally read.
- **Scannable prose:** One idea per paragraph, blank line between paragraphs. Bold sparingly (at most the action, decision, or risk); never bold every bullet lead-in. Use code formatting only for literal commands, identifiers, or paths the reader needs to copy or match.
- **Structured lists & risks:** Numbered lists for ordered steps, bullets for parallel items, tables only when comparing attributes. Keep risks, open questions, and real limits visible rather than buried in collapsed sections.

## Slack messages

The first line appears in notifications and previews; put the ask or takeaway there. Never use em dashes.

- **1:1 DMs:** Jump straight in (skip "Hey `<Name>`,", soft-deadline filler like "when you have a minute", trailing "Thanks.", and empty offers). Quick answers, conflict fixes, and re-review pings are one plain sentence without backstories, diff recaps, or flake heads-ups. For peer handoffs, stay matter-of-fact and leave sequencing in their court without naming their manager.
- **Channel posts & standups:** Lead with the outcome or measurement in plain language; put methodology, logs, and granular numbers in a thread reply. Keep standups to short high-level bullets without noisy backtick pills around ticket keys, pipeline names, or service names. For multi-PR review lists, use one tight title + link per bullet and do not call out individuals publicly.
- **Links & copy-paste drafts:** Use inline Markdown anchor links (`[#123](url)`, `[PROJ-42](url)`), never bare URL bullets or raw Slack `<url|text>` mrkdwn. Reference repo files by clickable basename (`[foo.ts](url)`), not full paths. Write multi-line or copy-paste drafts to `/tmp/*.md` so Eric can `pbcopy` them cleanly.
- **Formatting:** Headings and tables do not render in Slack; use a short bold label on its own line instead of a heading, and a list or code block instead of a table.

For real examples in Eric's voice, see `~/.local/share/agent-references/slack-examples.md`.

## Jira tickets and comments

Lead with why the work matters and what should change. Descriptions hold the task and acceptance criteria; put progress in comments (result or blocker first, then next step) and rely on Jira timestamps instead of repeating dates.

- Keep comments short, plain, and scannable: leave threads to pull on rather than full specs, version inventories, or bolded opening conclusions.
- Use clickable descriptive links instead of bare URLs. Keep local worktree paths, agent-resume notes, and command/build inventories in the working handoff.
- Frame peripheral or other-team items as a brief "by the way" addendum rather than a co-equal bullet.

## PR descriptions

Write for the human deciding how to review the change. Aim for roughly 100-250 words across the template's required sections (shorter for small changes; add detail only for a design choice, risk, dependency, or rollout decision). Preserve the template's headings and add no subheadings beneath them.

- Link the Jira ticket where the template expects it (or near the top). Do not invent one when none exists.
- Explain what changes and why in plain connected prose, one paragraph per line. Include a concrete example or implementation detail only when it helps assess the design. Use a table only when the comparison drives the decision.
- **Testing:** Summarize verified behavior and any material gap with one or two evidence links. Skip command lists, routine hooks, test counts, intermediate SHAs, and agent review narration unless an item changes the review decision. Required AI disclosure names the models and primary task briefly.
- **Deployment:** State material permission changes, auto-apply triggers, unrelated plan actions, blockers, and rollback constraints once, clearly.
- Link external evidence (live runs, decisions, unchanged callers) pinned to a commit when it matters. On updates, replace stale text rather than appending a progress log. Cut anything already obvious from the diff or CI UI.

If a required screenshot or graph cannot be captured, leave a precise placeholder:

```html
<!-- TODO: paste screenshot of <dashboard/query> showing <metric> here -->
```

## PR review comments

A PR comment or reply under Eric's name is a short note to a colleague; keep structured findings (severity, counter-evidence, full quotes) in the report to Eric. No em dashes, headings, lists, bold, or severity labels.

- **New findings:** Write two or three plain sentences (at most one short paragraph): what happens, why it matters, and the fix if simple. Describe behavior in human prose instead of chaining internal symbol names, and drop filler adverbs or obvious rebase/CI notes. Match certainty to evidence ("I think" for unobserved consequences), link only what the author needs (pinned to commit and line), and add a suggestion block for a 1-2 line fix. Only add an untested caveat when it materially changes how the author should weigh the comment.
- **Replies & approvals:** Keep to one short line (acknowledgment + action, or confirmation + link). Never restate the reviewer's point or the diff.
- **Terminal previews:** Show the raw Markdown block when previewing comments with links so Eric can verify anchor syntax.

Example:

> Nightly deploys are started by `deploy-bot[bot]` ([example run](...)), and the action won't run for a bot unless it's listed in `allowed_bots` ([docs](...), [the check](...)). So I think nightly deploys will show the fallback note instead of a summary, and manual runs wouldn't catch it.

> Good catch. I'll reword the comment.

> Confirmed: same pair main already requires ([link](...)).

## Documents and HTML pages

For substantial Google Docs, formatted documents, and reader-facing HTML (explainers, review walkthroughs, or shareable reports), read [Typography](typography.md) (shared principles plus the relevant medium section). Skip it for PR descriptions, Slack, plain Markdown, and small edits.

For shareable issue, investigation, or UX comparison pages under Eric's name:
- **Stand alone for an insider:** Assume company/org context (skip basic org counts/lists), write in a concise first-person human voice, and describe UI behavior in plain language instead of raw internal IDs or widget shorthand.
- **Settle checkable unknowns:** Look up answers you can reach via docs, code, or read-only checks before writing; state only real permission limits briefly.
- **Skip AI artifacts:** Treat Terraform as source of truth where it governs infra (don't prove both Terraform and live state match), drop clock-time precision, and omit session-only jargon or "what we didn't check" noise. For first-contact issue reports to another team, stick to the issue and how to verify it; save asks for later.

## Comparison diagrams

Keep matching nodes in the same order and positions across before/after views. Change only the relevant edge or state. In GitHub Mermaid flowcharts, an invisible `~~~` edge can reserve a rank in the before view; omit edge labels when they shift matching nodes.
