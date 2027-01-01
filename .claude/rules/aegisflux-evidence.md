# Evidence
<!-- AegisFlux-Harness 11.0.0: a copy of the plugin's rule, refreshed by `aidlc rules sync`; write your own rules in other files. -->

- **Support every claim.**
  - Why — A later session needs a verifiable result.
  - How — Cite command output or `file:line`.

- **Identify skipped checks.**
  - Why — An unreported gap can look like a pass.
  - How — Write `not run: <reason>` and name any substitute evidence.

- **Show the expected failure before the fix passes.**
  - Why — An always-green test may prove nothing.
  - How — Show both runs or disclose the missing red run.

- **Use independent evidence to clear a review finding.**
  - Why — Your own Non-Goal or Assumption cannot resolve the owner's intent.
  - How — Cite code, a test or the source ticket. Otherwise mark it `deferred:` for the owner.
