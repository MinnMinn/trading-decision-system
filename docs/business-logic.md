# Business logic

The domain flows as the code runs them. Source code is authoritative; specs and ADRs are linked, not restated.

Related: [architecture.md](architecture.md), [data-model.md](data-model.md), [api-contracts.md](api-contracts.md), [events.md](events.md), [configuration.md](configuration.md), [security.md](security.md), [troubleshooting.md](troubleshooting.md), [design](architecture/SYSTEM-DESIGN.md), [ADRs](adr/README.md).

## Current operating facts (as of 2027-01-01)

| Fact | Effect | Source |
|---|---|---|
| Event calendar `covers_through` is `2026-12-31T23:59:59Z` | `event_risk.load` raises `CalendarUnavailable` (stale); new entries are blocked on both execution paths | `docs/architecture/event-calendar.json`, `scripts/event_risk.py` |
| `pilot-selection.json` has `setups: []` | The pilot opens no new trades | `docs/architecture/pilot-selection.json` |
| `automation-config.json` has `layers.pilot: false` | The pilot is gated off by `automation_gate` | `scripts/strategy-runner.py` |

## Execution paths

There are three, and they do not share all gates.

| Path | Entry point | Driver | Venues |
|---|---|---|---|
| Pilot | `scripts/strategy-runner.py` | `scripts/pilot-loop.sh`, `scripts/automation.py` | Binance USDT-M testnet (`futures`), MT5 demo (`mt5`) |
| Forward book executor | `scripts/forward_cycle.py` -> `scripts/fvg_demo.py` `tick` | `integrations/windows/install-forward-task.ps1`, `integrations/launchd/com.tyme.trading.forward.plist` | MT5 demo only |
| Manual | `.claude/commands/analyze.md`, `.claude/commands/execute.md` | A human in an interactive session | Binance Spot via `scripts/binance-testnet-order.sh` |

| Gate | Pilot | Forward book | Manual |
|---|---|---|---|
| `decision_order.Trace` (17 steps) | yes | no | no |
| `trading_system` dependency classes | yes | no | no |
| `account_profile.entry_gate` / `halt_check` | yes | no | no |
| `quality.assess` states | yes | no (own `data_ok`) | no |
| `event_risk` | yes | yes | yes (command step 2) |
| `confluence.py` | no | no | yes (command step 6/8) |
| Human confirmation | no | no | yes (`/execute`) |

## Data normalization and point-in-time

| Concern | Code | Behaviour |
|---|---|---|
| Normalized series | `normalized.load(symbol, tf, base)` | Returns `{candles, provenance, raw_header}` |
| Bar availability | `normalized.available_time` | Bar open + one bar |
| Grid snapping | `normalized.snap_series` | 2 second tolerance |
| PIT primitives | `pit.admit`, `pit.assert_admissible`, `pit.series_as_of`, `LookAheadError` | `availableTime == decisionTime` is admissible |
| Live forming bar | `strategy-runner.drop_forming` | Removes the unfinished bar |
| Structure confirmation delay | `scripts/structures.py` `available_at` | Pivot, FVG and pool become known only after confirming bars |
| Live scan window | `live_rules.read_at`, `ict-scan.causal_window` | Reads a full window only |
| Backtest cut | `backtest-methods.load` with `_PIT_CUTOFF` | Uses `pit.series_as_of` |
| Look-ahead prober | `scripts/leakage.py` | Used by the backtest tests |

Live candle caches: `data/live/candles-cache` (crypto), `data/live/mt5-bridge` (CFD). Feed continuity is observed by `feed_health.observe` (states in `docs/architecture/feed-health.json`). MT5 time conversion: [ADR 0006](adr/0006-2026-09-25-mt5-live-time-conversion.md).

## Data quality

`scripts/quality.py` `assess()` checks in this order: MISSING, INVALID (structural), PARTIAL (holes, continuous markets only), UNKNOWN (no `last_updated`), STALE (more than `normalized.STALE_AFTER_BARS` = 3 bars), FRESH.

| State | `DEFAULT_ACTION` |
|---|---|
| FRESH | usable (`USABLE = ("FRESH",)`) |
| STALE | WAIT |
| MISSING | NO_TRADE |
| PARTIAL, INVALID | BLOCK_ENTRY |
| UNKNOWN | HUMAN_CONFIRMATION |

- The pilot calls `_require_quality`: live raises, replay records `QUALITY_FLAGS`.
- The backtest flags PARTIAL and INVALID and does not raise.
- `normalized` provenance carries a second, separate vocabulary in `quality`: AVAILABLE, STALE, MOCK, UNAVAILABLE.

## Evidence and derived analytics

| Module | What it defines | Wired? |
|---|---|---|
| `evidence.py` | `EVIDENCE_KINDS`, `observation()`, `admissible()` | No callers outside tests and its own CLI |
| `footprint.py` | `build` / `classify` / `from_vendor`, `VENUE_RULE`, `TICK_RULE` | No callers; no provider supplies raw trades |
| `aggregated.py` | `load` / `attribute` / `describe` for multi-venue figures | No callers |
| `integrations/bookmap` | Read-only recorder | Not used by any decision; [contract](contracts/bookmap-recorder-frames.md) |

## Methodologies

Registry: `docs/architecture/methods.json`, read by `scripts/methods.py`.

| Dimension | Markets | Code | Live status |
|---|---|---|---|
| `wyckoff` | crypto, cfd | `wyckoff_rules.py` (`detect_accumulations`, `detect_distributions`, volume profile, SOT), `htf_context.wyckoff_bias` | Mechanical rules |
| `ict` | crypto, cfd | `ict-scan.py` (`analyze`, `setup_candidate`), `structures.ict_analysis`, `htf_context.ict_bias` | Mechanical rules |
| `footprint` | crypto | agent `flow-agent`, fixtures | No connected provider; `methods.live_sourced` is False |
| `heatmap` | crypto | agent `liquidity-agent`, fixtures | Same as footprint |

- Runner methods: `WYCKOFF-BOOK` (market entry), `ICT` (limit entry), `COMBINED-BOOK` (`runnable: false`).
- `methods.dispatch_plan` separates `engaged` (may qualify a trade) from `analysed` (read only; default scope `available`).
- Bias engagement follows `/automation` flags per market. Two engaged methods that disagree give `neutral` (`htf_context.bias_of`).
- Decision and chart read one structure source, `structures.py` ([ADR 0009](adr/0009-2026-09-28-one-structure-source-for-decision-and-chart.md)).
- `automation-config.json` currently has `ict: true` and the other dimensions off.

## Setups

| Family | Where defined | Consumed by |
|---|---|---|
| Pilot rows (`id`, `method`, `tf`, `symbols`, `execution`, `htf`, `mgmt`) | `pilot-selection.json` | `strategy-runner.load_setups` |
| Book setups `E5` (FVG retrace), `H7`, `G9` (intraday trend), with per-instrument evidence status | `setups.json`; `rule_ref` must resolve | `registry.py`, `fvg_demo.py`, `scripts/research/edge_census.py` |

Pilot signal functions: `ict_live_setups`, `setups` / `setups_wyckoff`, HTF filter `htf_pass` (None is treated as fail when `htf` is required), `rr_reason` (minimum R:R from `analysis-params.json`, net of fees; exit priced as taker; fails closed). ICT is not scannable on 2H or 30m (`unscannable_tf`).

Setup rules are hashed by `setup_version.py` so a trade records the rule version it ran under.

## Trading System and dependency classes

`scripts/trading_system.py` reads `docs/architecture/trading-systems.json`.

- Roles: REQUIRED_FOR_DECISION (the gating role), OPTIONAL_FOR_ANALYSIS, VISUALIZATION_ONLY, RESEARCH_ONLY.
- `assert_may_gate` raises `NotGating` for a non-required dependency.
- `reclassify` only raises a role. An unknown context resolves to REQUIRED.
- Conditional requirements (`only_when`): `setup.htf`, `setup.method_requires`, `preset.engages`.
- Systems: `scalping`, `day`, `swing`, `cfd-scalping`, `cfd-day`, `cfd-swing` (profile `pilot-v1`). Books: `fvg-book` v1 RETIRED, v2 APPROVED, each with a content digest (`book-v1` profile).

## Decision ordering and gating (pilot)

Order and outcomes: `docs/architecture/decision-order.json`, `scripts/decision_order.py`. Only `strategy-runner.py` calls it. Out-of-order recording raises `OrderViolation`.

```mermaid
flowchart TD
  T[tick] --> S{STOP file?}
  S -- yes --> CP[cancel pending orders]
  S -- no --> G{automation_gate}
  G -- blocked --> X[exit tick]
  G -- ok --> H[equity, account_profile.halt_check, survival check]
  H --> M[manage positions then pendings, reconcile venue state]
  M --> L[per setup, symbol, side]
  L --> D1[1 market  2 data quality  3 event precheck]
  D1 --> D2[4 session  5 account  6 applicability]
  D2 --> D3[7 evidence  9 setup  10 entry  11 expectation]
  D3 --> D4[12 risk  13 risk validation  14 final event]
  D4 --> D5[16 eligibility  17 execution instruction]
  D5 --> O[place_limit or place_market]
```

- Steps 8 (discretionary methodology) and 15 (contradiction / confluence) are skipped on the live path and absent in the backtest.
- Outcomes: OK, SKIPPED, WAIT, NO_TRADE, BLOCK_ENTRY, UNKNOWN, HUMAN_CONFIRMATION.
- Signals are deduplicated through `state.seen` (last 800).
- `replay` and the `/analyze` path use the same ordering registry only where stated in `decision-order.json`.

## Confluence and contradiction

- `confluence.check(record, instrument, engaged)`: a dimension is eligible only if the preset engages it and its data is live and fresh; ineligible lanes score 0; event risk is never a dimension.
- Modes (`methods.MODES`): SOLO (minimum 1, threshold 85), NORMAL (2, 70), ENHANCED (3, 80), STRICT (3, 85), each with a contradiction tolerance.
- The only caller is `/analyze`. Neither automated path computes a Confluence Score.
- The single automated contradiction handling is the two-method bias disagreement in `htf_context`.

## Event and news risk

`scripts/event_risk.py` with `docs/architecture/event-calendar.json`. Background: [event-calendar.md](architecture/event-calendar.md).

| Rule | Behaviour |
|---|---|
| Window | Policy 10 min before and after; overlapping windows are unioned (`windows`) |
| Relevance | By instrument currencies and aliases (`relevant`) |
| PIT | Only events visible at `decision_time` (`visible`); `effective_time` picks actual over scheduled |
| State | CLEAR, BLOCKED, UNAVAILABLE; `blocked()` is True for anything but CLEAR |
| Fail-safe | Missing, malformed, no snapshot id, or stale: `BLOCK_ENTRY` |
| UNKNOWN impact | Gates only when `mode="STRICT"`; no live caller passes it. The pilot logs `unknown_event_disclosed` |
| Open positions | `existing_position_action` (default HOLD) has no caller |
| Pilot extras | `account_profile.tighten_calendar`; resting orders are cancelled during a blackout (`manage_pending`) |

## Sessions

`scripts/sessions.py` with `sessions.json`: `london`, `ny_am`, `ny_pm`, `asia`, `off`, each in an IANA zone (DST-aware), with precedence and weekend gating. `sync-sessions.py` propagates the definition. Background: [session-model.md](architecture/session-model.md).

## Account and risk sizing

| Topic | Behaviour | Code |
|---|---|---|
| Ceiling | `max_risk_pct` 0.01, one source | `risk-config.json`, `trading_env.MAX_RISK_PCT` |
| Pilot risk | `min(MAX_RISK_PCT, PILOT_RISK_PCT or 0.005)`; x0.5 after 2 consecutive losses | `strategy-runner.py` |
| Pilot size | Loss at stop including round-trip fees equals risk USD; notional cap 0.25 x leverage | `size`, `mt5_lots`, `risk_model.costs` |
| Pilot fill check | `revalidate_fill` only logs `fill_risk_breach` (tolerance 0.10) | `strategy-runner.py` |
| Book risk | `min(system risk_pct, MAX_RISK_PCT)`; dd3 throttle x1 above 97% of initial, x0.5 above 94%, else x0.25 | `fvg_demo.py` |
| Account rules | 17 rule keys, all required; `entry_gate`, `halt_check`; objectives never gate | `account_profile.py`, `account-profiles.json` |
| Portfolio exposure | `exposure.quota` / `report` / `release` per owner and (symbol, side) | Not called by any runner |
| `risk_model.validate` | Named pass/fail/UNKNOWN checks | No caller |
| Trader constraints | Tighten only | `trader_constraints.py` |

Accounts and assignments: one market, one broker, one live Trading System per account; policies DRAIN (default), CLOSE, BLOCK ([ADR 0010](adr/0010-2026-10-03-one-account-one-market-one-live-trading-system.md)). CLI: `scripts/accounts.py`; validator: `scripts/registry.py`. Note: the `pilot-mt5-demo` profile rules (including the 15% total drawdown halt) are not applied by `fvg_demo.py`.

## Execution and safety gates

| Gate | Pilot | Forward book |
|---|---|---|
| Real money | Refuses `execution.environment == "real"` | Bridge must report demo; registry rejects `real_money`; EA `InpDemoOnly` |
| Kill switch | `data/live/STOP`, account `STOP` | Same |
| Key scope | `execution_safety.gate_reason` (no withdrawal permission) | n/a |
| Terminal identity | `mt5_assert_identity` (`MT5_ACCOUNT_LOGIN`) | `_wrong_terminal` (`login_ref`) |
| Allowlist | `instruments.json` | Same, re-checked by `mt5-order-bridge.py` |
| Stop protection | Stop placed after fill; failure triggers emergency close, then halt (`UnprotectedPositionError`) | Every order carries its stop |
| Errors | Halt after 3 (`ERROR_HALT`) | Per-account isolation |

Orders: pilot ICT uses post-only limits (`place_limit`), Wyckoff uses market (`market_fill`). Latency spans are recorded by `latency.py` (`latency-model.json`).

## Pilot loop

- `manage_position`: TP/SL detection, breakeven at +1R on a closed candle when `mgmt == "be"`, time stop after H bars.
- `manage_pending`: expiry and blackout cancellation.
- `drill_signal` places a rehearsal order; it is flagged `drill` and excluded from statistics.
- `pilot-loop.sh` then runs `journal.py all` detached.

## Forward book loop

```mermaid
flowchart TD
  C[forward_cycle, every 5 min] --> K[cycle.lock]
  K --> TS[MT5 time sync]
  TS --> R[research/fvg_forward: accumulate, scan, resolve]
  R --> OR[dispatch_order over accounts]
  OR --> F[fvg_demo.tick per account]
  F --> Gt{demo, terminal, ACTIVE + assignment, STOP, data_ok, event_risk, volume_min, volatility}
  Gt -- pass --> P[limit at FVG edge E5 or market breakout H7/G9]
  Gt -- fail --> LG[events.jsonl]
```

- One filled trade per (symbol, server day, side) (`done_keys`); the sibling order is cancelled.
- Exits: time exit after h bars, flat before broker rollover.
- Intended and actual prices are logged for implementation shortfall.

## Scanner

`scripts/scan-loop.sh` (launchd, 60 s) runs per style: fetch bars, `ict-scan.py`, append events to `data/live/events.jsonl`, then `model-read.sh` detached. It never places orders. Style timeframes: scalping 15m, day 1H, swing 4H (`automation.HORIZON_TF`). Timeframe tiers: [timeframe-mapping.md](architecture/timeframe-mapping.md).

## Backtest

`scripts/backtest-methods.py` (`scan`, `walk`, `simulate`).

| Topic | Behaviour |
|---|---|
| Rules | ICT via `ict_setups_live` (the live scanner); Wyckoff via `wyckoff_rules` |
| Same bar stop and target | Loss |
| Admission | `simulate` refuses trades in news windows or disallowed sessions when a calendar / sessions are supplied; account profile tightens |
| Booking | P&L booked at exit time, in exit order |
| Costs | Flat fee per side, or `real_costs` profile (spread + swap) |
| Not modelled by default | slippage, funding, spread, min notional, lot step, partial fills (`EXECUTION_ASSUMPTIONS`) |
| Sizing | Price distance only unless `live_parity_sizing=True`; live sizing includes fees |
| Validity | `assess_run` -> `research_validity` verdict VALID / FLAGGED / INVALID / UNVERIFIED |
| Reproducibility | `snapshot.dataset_snapshot` and `backtest_config_snapshot` |

## Validation, OOS, selection

- `stability-report.py` produces rows per configuration, including a held-out `oos6m` block.
- `rank-setups.py` is the single writer of `pilot-selection.json`: a candidate must pass every horizon criterion in `selection-criteria.json` in sample and out of sample, plus data-sufficiency preconditions; no top-N ([ADR 0008](adr/0008-2026-09-26-criteria-based-selection-replaces-top-n.md)).
- `fund-search.py` / `prop-search.py` run pre-registered cell searches recorded in `research-ledger.json`.
- `validation.py` (`validation.json`: SURVIVED / REFUTED / NOT_RUN) is referenced only by `outcomes.py`.
- `versioning.py` (reproducibility grades, version numbers) has no non-test caller.
- `research_ledger.py` counts experiments and one-way OOS exposure; its docstring states no period is untouched.

## Experiments and failure learning

```mermaid
flowchart LR
  B[baseline backtest] --> CL[cluster losses: method, session, vol_type, via]
  CL --> CA[declared candidates: improve-candidates.json]
  CA --> BT[backtest each candidate]
  BT --> ER[sealed experiment.Record in docs/experiments]
  ER --> RK[ranked report]
  RK --> H[human decision, outside the script]
```

- `improve-loop.py` never writes `pilot-selection.json`, `methods.json` or `trading-systems.json`.
- Lifecycle, fields and decisions: `experiments.json` (APPROVED, REJECTED, DEFERRED, PENDING).
- Outcome states and causes: `outcomes.json`; NO_TRADE and BLOCKED_ENTRY are evaluation states, not failures. Used only by the improve loop.
- `docs/experiments/` holds improve-loop records dated 2026-09-24, plus `fund-search` and `prop-search` material.
- Research direction constraint: [ADR 0007](adr/0007-2026-09-26-self-improvement-roadmap-and-methodology-fidelity.md).

## Ranking

`ranking.py` (`ranking.json`): lexicographic objectives, no universal score; `ab()` refuses when arms differ on items that must be identical (news A/B). Metrics: `performance.py` (`performance-metrics.json`, each with a minimum sample). Page: `system-ranking.py`.

## Journal

`scripts/journal.py`: `sync-pilot` turns pilot log rows into `trades/<id>.md`; `index` rebuilds `trades/index.jsonl`; `views` writes the edge log and mistake database; `stats`, `review`, `render`. Drills are excluded from statistics. The journal reads pilot logs only, not the forward book's `events.jsonl`.

Expectations: `expectation_producer.from_signal` (runner) and `from_plan` (journal) create `expectation.py` records whose `original` is immutable. Nothing outside tests calls `actual_vs_expected`.

## Gaps

- No automated path implements steps 8 and 15, footprint, heatmap or evidence records.
- The forward book bypasses decision ordering, dependency classes, account-profile rules and `quality.py`.
- Whether the launchd jobs or Windows task are installed and running cannot be established from source.
