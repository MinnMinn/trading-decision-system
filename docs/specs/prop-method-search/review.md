---
round: 2
---
## Checklist
- acceptance: pass — round 2 found each claimed fix in the code; 420 tests passed, every `Verify: test` criterion has passing tests. By check: PMS-18 `propfinder status` lists seven families above 0; PMS-25 `demo-check` opened BTCUSD 0.01 with its stop on FTMO-Demo and closed it; PMS-28 four views looked at, no console error; PMS-30 the documents of both pages compared equal apart from the reading time and live prices; PMS-33 uninstall and install run on the real task, the old system is in the branch's history
- standards: pass — no stubs, debug output or commented-out code in the diff; old behaviour is removed, not wrapped; ruff clean
- tests: pass — the new tests assert results and failed before their fix: tests/test_executor.py:304-342, tests/test_live.py:189-218, tests/test_run.py:187-202, tests/test_gate.py:74-77, tests/test_pipeline.py:74-87
- security: pass — guards.py refuses any account that is not a demo, the 1 % cap holds at the worst accepted fill (guards.py:25-27, broker.py:85-86), downloads stay on https (fetch.py:11-19), fixtures hold no real account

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

Round 2 (on the fixes):
- [x] R19 (warning): propfinder/live/executor.py — a late signal cancelled the resting order and replaced it with nothing — fixed: a5c96ca
- [x] R20 (warning): propfinder/live/runner.py — one bad journal row could stop the loop that looks after positions — fixed: a5c96ca
- [x] R21 (warning): propfinder/costs.py, gate.py — results before and after the stricter rules are mixed in the ledger — cleared: every trial records its costs and code version (pipeline.py `discover`); the owner was told; nothing had passed confirmation
- [x] R22 (warning): .github/workflows/tests.yml — are the pinned commits the named tags — cleared: compared with `gh api`, v5 and v6 match
- [ ] R23 (warning): propfinder/live/executor.py — when an order given up on turns up after a newer one was sent, both stay open; the 1 % and 2 % caps still hold
- [ ] R24 (nit): propfinder/methods/orderflow.py — INSIDE_BARS must be extended by hand when such a setup is added
- [x] R25 (nit): propfinder/live/runner.py — one unreadable symbol stopped the care for all positions — fixed: a5c96ca

Verdict: APPROVE
