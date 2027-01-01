# Spec integrity
<!-- AegisFlux-Harness 11.0.0: a copy of the plugin's rule, refreshed by `aidlc rules sync`; write your own rules in other files. -->

- **Reopen approved text before changing it.**
  - Why — Approval covers the exact spec or plan.
  - How — Ask, run `aidlc advance <f> proposed --back --reason "..."` (`specified` for plans), edit and reapprove. Do not edit around a blocker: report it. At `integrated`, Learn amendments use `aidlc approve` again.

- **Identify additions to the request.**
  - Why — A reviewer needs to distinguish your choices from the owner's words.
  - How — Mark them `Assumption:` or `(added)`.

- **Leave test acceptance boxes to the engine.**
  - Why — They record proof.
  - How — Run `advance ... verified`. Tick only confirmed `Verify: check|manual` items and task checks proven by tests.
