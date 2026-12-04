---
name: walkthrough
description: Explain a PR, bug, codebase, or technical topic from zero context, one short beat at a time, letting the user say "proceed" or ask questions. Use when asked to walk through something step by step, start from zero, or avoid walls of text.
---

# Walkthrough

Build shared understanding incrementally before asking the user to verify claims or make decisions.

## Core loop

1. **Plan the narrative arc silently.** Do not print an outline, summary, or preamble up front.
2. **Deliver one beat per turn:**
   - **1–2 short sentences max.** No bullet lists, no code blocks, no raw file paths, commit SHAs, or symbol dumps unless the user asks for proof.
   - **Assume zero prior context** for the domain, product, or diff. Translate internal terms and jargon in plain language on first mention.
   - **Make each beat build causally on the last.** Use a simple concrete example (`Package 1` / `Package 2`, `Service A` / `Service B`) when explaining a mechanism or edge case.
3. **End every beat with a brief cue:** `Say "proceed" or ask a question.` (At natural branch points, offer a clear choice, e.g. `Walk through the rest, or jump to the decision?`)

## Narrative arcs

Choose the shortest arc that gives the user enough mental model to verify and decide:

- **PR / code review:**
  1. Why the change exists (the problem or motivation in plain terms)
  2. High-level verdict and CI/merge status
  3. Concrete setup for the key finding or mechanism
  4. Why the finding is real vs. hypothetical (concrete evidence, not speculation)
  5. What the fix or alternative looks like
  6. Only after understanding is confirmed: review decision and draft comments

- **Bug / incident / architecture / doc:**
  1. What the system is supposed to do
  2. What is actually happening
  3. Root-cause mechanism (with a concrete 2-part example if helpful)
  4. Concrete evidence
  5. Options and tradeoffs

## Handling user turns

- **"Proceed" / "next" / "ok"**: advance exactly one beat.
- **Question or tangent**: answer in **1–3 crisp sentences** (plain language first, repo/domain specifics only as needed). If the tangent opens a useful follow-up question, briefly offer it; otherwise re-anchor (`Back to the walkthrough — proceed, or dig deeper here?`).
- **Mid-walkthrough side action** (e.g., drafting a Jira comment, checking a doc, asking a second model): handle that side loop normally, then remember where the walkthrough paused and offer to resume or skip ahead.
- **"Jump to the decision / draft"**: skip ahead as requested. If the user then says they still don't follow or can't verify the claim, **immediately reset** into 1-sentence walkthrough mode focused solely on proving that specific point.

## Rules to keep it sharp

- Never front-load a "quick summary" or decision card before beat 1 once walkthrough mode is active.
- Never cheat the 1-sentence limit by cramming four semicolon-joined clauses into a run-on sentence.
- Distinguish established domain conventions from repo-specific quirks or temporary migrations when the user asks "is this normal?"
- Hold off on drafting external comments, edits, or approval recommendations until the user signals they follow and are ready to act.
