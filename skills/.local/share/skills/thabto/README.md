# THABTO — Two Heads Are Better Than One

THABTO gives one question to two or more AI models. Each model answers on its own, reviews another model's answer, and then revises its answer. The agent that started the run (the coordinator) reads the results and writes one final answer. It also records which claims the models disagreed on and how it ruled on each claim, so you can compare models over time.

`SKILL.md` holds the instructions that the coordinator agent follows. This file explains the tool for people.

## Start a run

Name THABTO in your request to Claude Code or Codex:

> use thabto to investigate why the nightly export job stalls

> use thabto to review the retry logic in `scripts/deploy.py`

The coordinator writes your request and the relevant context to a task file, runs the driver, and reports progress. A run with the default models takes about 10–20 minutes. THABTO starts only when you name it.

Each model runs as an ordinary agent on your machine, with the same trust as your other unattended sessions: shell, network, your normal credentials, and file writes. The only isolation is that every model works in its own git worktree, a private checkout of the repository at its current HEAD, created inside the run directory. A model can run commands, builds, tests, and experiments there and write anywhere inside its worktree. Its rules forbid touching your other checkouts or other worktrees, pushing, posting to GitHub, Slack, or Jira, deploying, writing to shared or production systems, and printing secrets. MCP servers are off in every child; that is a reliability and context-cost choice, not a security one. If the workspace is not in a git repository, each model gets an empty scratch directory and is told not to modify the original path.

THABTO does not yet compare or merge the models' diffs, so it does not implement changes. For implementation work, use THABTO to investigate or design the change, then implement it in a normal session.

## What a run does

1. **Attempt.** Each participant answers the task in parallel. No participant sees another participant's answer.
2. **Review.** The driver shuffles the participants into a ring. Each participant reviews the next participant's attempt and lists errors and omissions. With two participants, they review each other.
3. **Revision.** Each participant that received a review revises its own answer. It can accept or reject each correction.
4. **Synthesis.** The coordinator reads the final answers under letters (A, B, …) rather than vendor names, because a model that knows whose answer it is reading favors its own vendor. It goes back to the attempts and received reviews when it must settle a claim, and writes one answer. Agreement between models counts as zero evidence; the coordinator rules on each claim from the sources. For each claim the evidence cannot settle yet, the answer names the check that would settle it.
5. **Verdict.** The coordinator records a `verdict.json` file. For each claim that decided the outcome, the file stores each participant's position (`asserts`, `disputes`, or `silent`) and the coordinator's ruling:

   | Ruling | Meaning |
   |---|---|
   | `supported` | Evidence shows the claim holds |
   | `rejected` | Evidence contradicts the claim |
   | `unresolved` | The evidence at hand cannot settle the claim. The verdict records the check that would settle it in `settle_by` |

   A claim that is plausible but unproven is `unresolved`. The finish script refuses a `rejected` ruling without evidence.

Each participant keeps one worktree through attempt, review, and revision, so a reviewer can rerun the commands and experiments its peer listed. When the coordinator records the synthesis, `thabto_finish.py` saves each participant's diff and untracked-file list in the run directory and removes the worktrees. A failed or cancelled run removes its worktrees when the driver exits.

Each stage starts a fresh process for each participant. A failed or timed-out participant drops out of the later stages. The run continues if at least two attempts succeeded.

## Participants

| Harness | Models | Permissions |
|---|---|---|
| Claude Code | Claude | Auto permission mode, default tool set; no MCP servers |
| Codex | OpenAI | `workspace-write` sandbox with network and built-in web search; escalations go to the configured automatic reviewer (`--approve-for-me`); no MCP servers |
| OpenCode | OpenAI only (`openai/…`) | `thabto-child` agent in `harness/opencode.json` (read, glob, grep, list, edit, bash, webfetch, websearch; task and question denied). OpenCode cannot limit writes to the worktree; the rules do |
| Pi | OpenAI (`openai-codex/…`) or Gemini through GitHub Copilot (`github-copilot/gemini-…`) | Tools read, bash, edit, write, grep, find, ls; no web tool; only the bundled deadline extension for Gemini. On the first turn in the final 20% (up to 120 seconds), tools turn off so it can report evidence and gaps before the hard timeout. |

Claude runs only in Claude Code, because Anthropic's terms limit Claude subscription sign-in to Anthropic's own apps. The driver rejects a Claude model on OpenCode or Pi, and it removes Anthropic credentials from the environment of those harnesses.

The default pair is `claude-opus-5-5` and `gpt-6.1-sol` at `high` effort. For a hard task, ask for the frontier pair (`fable` and `gpt-6-astra`); `xhigh` is the effort ceiling. To run more than two participants, or to compare harnesses with the same model, ask for specific participants, for example "use thabto with codex, opencode, and pi on gpt-6.1-sol". Gemini is an opt-in third opinion only. To include it, ask for a Pi participant on `github-copilot/gemini-4-carbon`; Pi must be signed in to GitHub Copilot. A third head adds claims to check; it does not settle disputes, because a two-to-one split is not evidence.

## Read the scoreboard

```sh
python3 ~/.local/share/skills/thabto/scripts/thabto_stats.py
```

The report lists every run and the time and cost of each stage. The `final answer` line counts how the real outcome graded THABTO's answers: `correct`, `partly`, `wrong`, `unknown`, or `ungraded` for labels recorded before answers were graded. This line measures THABTO itself.

A per-model table follows. Its columns are:

| Column | Meaning |
|---|---|
| `runs` / `failed` | Runs the model took part in, and runs where it failed at some stage |
| `verdicts` | Runs with a recorded verdict |
| `selected` | Runs where the coordinator built its answer mainly on this model's answer. Most runs record `merged` |
| `right/wrong-on-disputed` | On claims where the models disagreed, how often this model's position matched the coordinator's ruling. Only rulings based on evidence count |
| `truth-wins` | Labeled runs where the real outcome showed this model, or both models, to be right |
| `attempt c/p/w` | How the real outcome graded this model's first attempt, before review: correct, partly, wrong. The first attempt is what you would have received from this model alone |

`right/wrong` measures agreement with the coordinator, which is itself a model and can be wrong. `truth-wins` measures agreement with what actually happened. Use `truth-wins` to decide which model is more accurate. Compare `attempt c/p/w` with the `final answer` line to see what review and synthesis added over a single model.

Add `--json` for machine-readable output.

## Label the real outcome

After the real answer is known, such as a merged fix, a confirmed root cause, or a metric that settles the question, record it on the run:

```sh
python3 ~/.local/share/skills/thabto/scripts/thabto_finish.py --pending
python3 ~/.local/share/skills/thabto/scripts/thabto_finish.py \
  --run ~/.local/state/thabto/<run-id> --label codex --answer correct \
  --note "PR 1234 merged codex's fix"
```

`--pending` lists runs that have no label or no answer grade yet, with the claims the models disagreed on. `--label` says which participant the outcome proved right: a participant name, `both`, `neither`, or `unknown`. `--answer` grades the coordinator's final answer, which is what you received: `correct`, `partly`, `wrong`, or `unknown`. A new label replaces the old label and note, so repeat the note when you add a grade to an older label. Label from independent facts such as metrics, logs, or merge state, or from the position you adopted. Use `unknown` when nothing settled the question. Another model's opinion is never a label.

### Let two judges label for you

Ask an agent to "label pending THABTO runs". The agent follows `LABELING.md`:

1. It gathers evidence for each pending run from Datadog, GitHub, Slack, and Jira, and saves it as `label-evidence.md` in the run directory.
2. A Claude Code judge and a Codex judge each read that evidence and the run, and each returns an outcome and an answer grade.
3. When both judges agree, `scripts/thabto_label.py` records the label. When they disagree, the agent shows you both rulings and you decide.

Runs that nothing has settled yet stay pending for the next pass. Start a pass whenever outcomes have had time to land, such as a week after a batch of runs.

## Run files

Each run is a private directory under `~/.local/state/thabto/<run-id>/` (or `$XDG_STATE_HOME/thabto/`):

| Path | Contents |
|---|---|
| `task.md` | The task each participant received |
| `worktrees/<letter>/` | Each participant's git worktree, present until synthesis is recorded; `scratch/<letter>/` when the workspace is not a git repository |
| `worktree-diffs/` | After synthesis, each participant's `git diff` against its base commit and its untracked-file list |
| `run.json` | Participants (with their worktree path, repository, and base commit), review ring and seed, status, and time and exit code for each stage |
| `attempt/<name>/`, `review/<name>/`, `revision/<name>/` | `prompt.md`, `command.json`, raw `stdout.log` and `stderr.log`, `answer.md`, and `error.txt` on failure |
| `blind/key.json`, `blind/<letter>/` | The letter each participant was shown as, and copies of its final answer, first attempt, received review, and error, each when it exists |
| `synthesis-prompt.md` | The list of final answers, by letter, that the coordinator reads |
| `synthesis.md`, `verdict.json` | The coordinator's answer and verdict, after synthesis |

A run's `status` is `running`, `awaiting_synthesis`, `synthesized`, `failed`, or `cancelled`. A run stays at `awaiting_synthesis` until the coordinator records a verdict.

## Source files

| File | Purpose |
|---|---|
| `SKILL.md` | Instructions for the coordinator agent |
| `scripts/thabto.py` | Driver: runs the attempt, review, and revision stages |
| `scripts/thabto_finish.py` | Validates and stores the synthesis and verdict, saves worktree diffs and removes worktrees; records labels |
| `scripts/thabto_stats.py` | Reads all runs and prints the scoreboard |
| `scripts/thabto_label.py` | Runs the two label judges and records labels they agree on |
| `LABELING.md` | The labeling procedure the agent follows |
| `harness/opencode.json` | Agent definition and permissions for OpenCode |

To add a harness, add one entry to `HARNESSES` in `scripts/thabto.py`. The entry gives the command, the function that reads the final answer, and the credentials to remove.

Edit the source in `wihli-dotfiles/skills/.local/share/skills/thabto/`, then run `./install.sh`. Run the tests from the repository root:

```sh
python3 -m unittest tests/test_thabto.py tests/test_thabto_finish.py tests/test_thabto_stats.py tests/test_thabto_label.py
```
