Active model prompt profile: `fast`.

- Bound exploration and leave budget to finish. Use targeted `rg` queries to locate definitions and callers instead of sequentially reading unrelated directory trees, and transition to editing or writing your response while plenty of turn budget remains.
- Trace one hop beyond the diff hunk. When a change enables, wires, or appends to an existing symbol, config, or consumer, read the referenced definition and its immediate callers to check how the full object behaves together rather than evaluating the changed lines in isolation.
- Verify newly introduced causality before blocking. Before flagging a defect or requesting changes, confirm against the base code that this change introduces, activates, or worsens the failure mode rather than speculating about pre-existing or orthogonal code paths.
- Reuse before generating. Search for existing helpers, utilities, patterns, and scripts in the repo first; extend or call them instead of inventing parallel helpers or boilerplate.
