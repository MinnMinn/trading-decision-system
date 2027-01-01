# Stop and ask
<!-- AegisFlux-Harness 11.0.0: a copy of the plugin's rule, refreshed by `aidlc rules sync`; write your own rules in other files. -->

- **Stop, show the diff and ask when the same failure happened three times, a change deletes data or needs a migration, code contradicts the spec, or a diff touches migrations, auth, payments, infra, CI files or destructive SQL.**
  - Why — Each is hard to undo or someone else's decision.
  - How — Instead of a fourth attempt, say what you tried. Wait for the answer before continuing.

- **A trust boundary is PII, auth, money, a new external surface or vendor, or a secret path. A new decision there is a feature, not a fix.**
  - Why — It needs a threat model and an approval, and a fix has neither.
  - How — Use the `aidlc` workflow for the decision.

- **Resolve missing interface contracts first.**
  - Why — Guessed endpoints and fields can pass local tests.
  - How — Ask until the source and every field are known.
