# Authority
<!-- AegisFlux-Harness 11.0.0: a copy of the plugin's rule, refreshed by `aidlc rules sync`; write your own rules in other files. -->

- **Only the user approves a spec or a plan, merges, releases or deploys.**
  - Why — Self-approval defeats the gate.
  - How — Wait for their command or explicit approval answer. Leave the PR open until they request a merge.

- **Use `--delegated` only in Claude Code when the request hands over decisions.**
  - Why — Delegation means nobody reviewed the document.
  - How — Cite the request and disclose delegation first in the report. In Codex, always wait for the user's standalone `$approve <slug>` or `$approve <slug> --plan`.

- **Never bypass a hook or gate, forge approval or add a CI waiver.**
  - Why — The next stage relies on that evidence.
  - How — Fix the finding. If the gate is wrong, report it and stop.
