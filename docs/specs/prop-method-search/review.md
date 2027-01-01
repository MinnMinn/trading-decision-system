---
round: 1
---
## Checklist
- acceptance: pending round 2
- standards: pending round 2
- tests: pending round 2
- security: pending round 2

## Findings
- [x] R1 (blocker): propfinder/web/snapshot.py — the page's redraw key was rounded, so new results showed late — fixed: 98bc0a8
- [x] R2 (warning): propfinder/live/broker.py — slippage at entry could push the risk above 1 % — fixed: 98bc0a8, size and guard use the worst accepted fill
- [x] R3 (warning): propfinder/costs.py — today's swap credits applied to eleven years — fixed: 98bc0a8, a credit counts as zero; the single spread snapshot remains a stated limitation
- [x] R4 (warning): propfinder/ideas.py — confirmation results reached the idea prompt — fixed: 98bc0a8
- [x] R5 (warning): propfinder/live/runner.py — demo trades never stopped a method — fixed: 98bc0a8
- [x] R6 (warning): propfinder/live/executor.py — an event of an unknown order broke the live page after a restart — fixed: 98bc0a8
- [x] R7 (warning): propfinder/live/executor.py — an order given up on that appears later got no care — fixed: 98bc0a8
- [x] R8 (warning): propfinder/run.py — interrupted sealed work was not retried after a restart — fixed: 98bc0a8
- [x] R9 (warning): propfinder/gate.py — 216 earlier tests were not counted — fixed: 98bc0a8; the spec's 177 is a wrong number in its narrative, to be amended at learn
- [x] R10 (warning): tests/test_pipeline.py — the sealed-data test could not fail — fixed: 98bc0a8
- [x] R11 (warning): tests/test_mt5_data.py — a login number in a fixture — cleared: compared with the account in the terminal, it is not the owner's; replaced in 98bc0a8
- [x] R12 (warning): propfinder/data/dukascopy.py, legacy.py — not called by the running system — cleared: PMS-1 requires four normalised sources, tests/test_sources.py and tests/test_exposure.py
- [x] R13 (warning): propfinder/follow.py — three footprint setups need trades inside each bar, published a day later, so they send no demo orders (departs from PMS-19) — deferred: build live footprints or not — resolved: the owner agreed on 2027-01-01 to leave them without demo orders for now
- [ ] R14 (nit): propfinder/live/brakes.py — after downtime the day's baseline is the first equity seen, not the day's opening equity
- [x] R15 (nit): propfinder/data/fetch.py — redirects could leave https — fixed: 98bc0a8
- [ ] R16 (nit): .github/workflows/tests.yml — gitleaks does not run in CI; actions are pinned since 8ba0f67
- [x] R17 (nit): propfinder/web/index.html — the pass rate of a candidate is the best of 24 plans — fixed: 98bc0a8, said on the page
- [x] R18 (nit): propfinder/live/executor.py — news and brakes were judged by the bar's time — fixed: 98bc0a8

Verdict: PENDING
