# Execution
<!-- AegisFlux-Harness 11.0.0: a copy of the plugin's rule, refreshed by `aidlc rules sync`; write your own rules in other files. -->

- **Keep long commands in the foreground.**
  - Why — The user needs to see progress.
  - How — Raise the command timeout up to 600000 ms. Past ten minutes monitor progress and explain the wait.

- **Show each stage and task.**
  - Why — Renaming the stage hides progress.
  - How — Track each stage separately. Add `Execute · T<n>: <title>` beside the stage task, never in its place.

- **Build one task at a time in this session.**
  - Why — The implementing session owns the decision.
  - How — Use subagents only for read-heavy or independent work. Check their results.

- **Rewrite wrong code within scope.**
  - Why — A flag, wrapper or shim preserves the defect. Git history already explains the past.
  - How — Pin required behavior with a test. Remove obsolete paths and comments about old behavior. Report broader rewrites for a decision.
