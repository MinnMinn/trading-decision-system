# Data model

Entities, relationships and invariants, using the code's names. No database: configuration is JSON in git, runtime state is JSON/JSONL files, trades are Markdown. Flows: [business-logic.md](business-logic.md). Configuration keys: [configuration.md](configuration.md).

## Relationships

```mermaid
erDiagram
  INSTRUMENT }o--|| MARKET : in
  PROVIDER }o--o{ CAPABILITY : declares
  ACCOUNT }o--|| ACCOUNT_PROFILE : "ruled by"
  ACCOUNT }o--|| PROVIDER : broker
  ACCOUNT ||--o{ ASSIGNMENT : "append-only"
  ASSIGNMENT }o--|| TRADING_SYSTEM : "binds version"
  TRADING_SYSTEM ||--o{ DEPENDENCY : classifies
  TRADING_SYSTEM ||--o{ SETUP : "book components"
  SETUP }o--|| METHODOLOGY : uses
  PILOT_SETUP }o--o{ INSTRUMENT : symbols
  TRADE }o--|| INSTRUMENT : on
  TRADE ||--o{ EXPECTATION : carries
  EXPERIMENT }o--|| TRADING_SYSTEM : "parent version"
```

## Registries (`docs/architecture/`)

| File | Entity / key fields | Reader | Invariants |
|---|---|---|---|
| `instruments.json` | `canonical`, `markets`, `market_types`, `analysis`, `research_only`, `display`, `execution`, `backtested`, `history` | `instruments.py` | The only symbol allowlist; execution is narrower than analysis; sync with `sync-instruments.py` |
| `providers.json` | provider: `venue`, `roles`, `capabilities`, `markets`, `adapter`, `auth`, `status`, `market_type`, `aggregation_scope`, `underlying_venues` | `providers.py` | `status` is connected, mock_only or not_built; only connected counts as live |
| `methods.json` | dimensions, runner methods, modes, presets | `methods.py` | `owns_invalidation` only for wyckoff and ict |
| `trading-systems.json` | `roles`, `dependencies{kind, produced_by, baseline_role}`, `dependency_profiles`, `systems{version, dependency_profile, account_profile}`, `books{market, versions}` | `trading_system.py`, `registry.py` | Approved or retired book versions carry a content digest; editing in place fails the load |
| `setups.json` | `methodologies`, `setups{methodology, version, rule_ref, params, evidence}`, `evidence_statuses` (VALIDATED, WATCH, REJECTED, RESEARCH) | `registry.py` | `rule_ref` must exist |
| `accounts.json` | `owners`, `accounts{owner, market, broker, account_profile, environment, real_money, bridge_channel, login_ref, credential_ref, symbol_map}`, `assignments{id, account, trading_system, version, effective_from, ended_at, open_position_policy, requested_by, reason}`, `states` | `registry.py`, `accounts.py` | At most one live assignment per account; history is append-only; `real_money` must be false |
| `account-profiles.json` | profile: `context_type`, `venue`, `environment`, `rules` (17 keys) | `account_profile.py` | Every rule key present; `research` environment is unroutable |
| `risk-config.json` | `max_risk_pct`, `default_risk_pct`, `max_portfolio_risk_pct`, `max_correlated_accounts`, `capacity_required_above_accounts`, `consecutive_loss_throttle`, `account_equity` | `trading_env.py`, `exposure.py` | `max_risk_pct` is the single ceiling |
| `decision-order.json` | 17 steps, per-path implementation, outcomes | `decision_order.py` | Steps recorded in order |
| `event-calendar.json` | `snapshot{id, covers_through}`, `policy`, `relevance`, `events{id, name, impact, scheduled_event_time, actual_release_time, available_time, status, currencies, countries, asset_classes}` | `event_risk.py` | No snapshot id or past `covers_through` means unavailable |
| `sessions.json` | session windows and zones | `sessions.py` | IANA zones |
| `pilot-selection.json` | `generated`, `mode`, `criteria`, `setups`, `disabled{id, horizon, market, symbols, tf, method, htf, mgmt, execution, rule_version, reasons}`, `horizons_without_system`, `oos_holdout`, `experiment_budget`, `sources`, `research_validity` | `strategy-runner.py` | Single writer `rank-setups.py` |
| `selection-criteria.json` | per-horizon thresholds and window | `selection_criteria.py` | |
| `automation-config.json` | `enabled`, `execution.environment`, `markets{instruments, dimensions, timeframes, analysis_scope}`, `layers`, `services`, `pilot_process`, `history` | `automation.py` | `/automation` is the writer |
| `experiments.json` | `lifecycle`, `fields` (22), `decisions` | `experiment.py` | Records are immutable |
| `research-ledger.json` | `budget`, `oos` periods, `fund_search` | `research_ledger.py` | OOS exposure is one-way |

Other registries, each read by the module of the same topic: `analysis-params.json`, `research-validity.json`, `validation.json`, `outcomes.json`, `versioning.json`, `ranking.json`, `performance-metrics.json`, `improve-candidates.json`, `execution-safety.json`, `latency-model.json`, `feed-health.json`, `test-coverage.json`, `ui-fields.json`, `i18n.json`, `artifacts.json`, `book-baseline.json`, `fund-search-cells.json`, `v-grid-ict.json`, `v-grid-wyckoff.json` (all under `docs/architecture/`).

## Schemas (`docs/architecture/schemas/`)

| Schema | Record | Enforced by |
|---|---|---|
| `trade-file.schema.json` | Trade front matter | `journal.py` (field order) |
| `narrative.schema.json` | Authored market narrative | `check-narrative.py`, `build-artifact.py` |
| `confluence-score.schema.json` | `/analyze` score record | `confluence.py` |
| `risk-calculation.schema.json` | `/analyze` risk record | Agent/skill contract; no script loads it |
| `data-validation-status.schema.json` | Source status block | `/analyze` step 1 |
| `automation-config.schema.json` | Automation config | Schema document |

## In-memory records

| Record | Fields | Invariants | Producer |
|---|---|---|---|
| Candle | `time`, `open`, `high`, `low`, `close`, `volume` | `time` is bar open, UTC | feeds, `history_store.py` |
| Provenance | `provider`, `source_venue`, `source_identifier`, `aggregation_scope`, `underlying_venues`, `symbol`, `canonical_symbol`, `market`, `market_type`, `timeframe`, `event_time`, `available_time`, `received_time`, `data_scope`, `freshness_seconds`, `quality` | Travels with the series | `normalized.py` |
| Evidence observation | `REQUIRED_FIELDS`, `FORBIDDEN_FIELDS`, `LADDER` | Not produced in any live path | `evidence.py` |
| Expectation | `id`, `original` (read-only), `state`, phases `before_entry`, `entry_area`, `after_entry` | States POTENTIAL, EXPECTED, CONFIRMED, REACHED, INVALIDATED, CANCELLED, UNKNOWN; `TRANSITIONS` only | `expectation.py` |
| Footprint bar | `source_trades`, `provider`, `source_venue`, `market_type`, `timestamp`, `aggregation_rule`, `price_levels`, `classification_rule`, `timeframe` | Derived and vendor bars are distinct; not produced live | `footprint.py` |
| Decision trace | Step outcomes | Ordered | `decision_order.Trace` |
| Research assessment | findings, checks | Dispositions only escalate | `research_validity.Assessment` |
| Experiment record | 22 fields in `experiments.json` | Sealed | `experiment.py` |

## Persisted files

Runtime directories under `data/live/` appear when their writer first runs; `mt5-bridge/`, `forward/` and `accounts/` are absent in this checkout.

| Path | Content | Writer |
|---|---|---|
| `data/history/ohlcv.<SYM>.<TF>.json` | `symbol`, `timeframe`, `candles`, `last_updated`, `_source` (single file or split gzip) | fetch scripts; read via `history_store.py` |
| `data/history/ftmo/`, `data/history/costs/` | Broker history and cost exports | MT5 exports, `real_costs.py` reads |
| `data/history/stability/` | Stability rows with validity stamps | `stability-report.py` |
| `data/live/market-data/`, `data/live/candles-cache/`, `data/live/mt5-bridge/` | Live bars | fetchers, MT5 EA |
| `data/live/events.jsonl`, `anchors.*.json`, `scan-state.*.json`, `prelim/` | Scanner output | `scan-loop.sh` |
| `data/live/feed-health.json` | Feed observations | `feed_health.py` |
| `data/live/pilot-futures/` | Pilot state and JSONL logs | `strategy-runner.py` (`save_state`, `log`) |
| `data/live/accounts/<id>/` | `state.json`, `events.jsonl`, `STOP` | `fvg_demo.py`, `strategy-runner.py --account` |
| `data/live/forward/` | `cycle.lock`, `cycle.log`, forward log | `forward_cycle.py`, `research/fvg_forward.py` |
| `data/live/exposure.json` | Cross-account exposure (not present; no runner calls the writer) | `exposure.py` |
| `trades/<id>.md`, `trades/index.jsonl` | Journal; index is derived | `journal.py` |
| `docs/experiments/`, `docs/backtests/` | Research records and reports | `improve-loop.py`, `rank-setups.py` |

### State shapes

| File | Fields |
|---|---|
| Pilot state | `started`, `pending{}`, `positions{}`, `seen[]`, `day`, `trades_today{}`, `errors`, `halted`, `last_tick`, `equity_basis`, `venues{equity_start, closed[], consec_losses}` |
| Account book state | `pending`, `open`, `done_keys`, `placed_gaps`, `initial_balance` |

Every book order, position and log line carries account, assignment and Trading System version. The first tick migrates `data/live/forward/` state into the account directory (`migrate_legacy`). On a fresh checkout or before that tick, account directories do not exist.

## Trade file

`trades/<YYYY-MM-DD>-<SYMBOL>-<NN>.md` with YAML front matter. Required: `id`, `instrument`, `date_opened`, `setup_type`, `direction`, `methodology_mode`, `market_regime`, `confluence_score`, `entry`, `stop_loss`, `targets`, `risk_pct`, `status`. The full field list is in [the schema](architecture/schemas/trade-file.schema.json).

- Pilot trades have `confluence_score: null`.
- `drill: true` rows are excluded from statistics.
- `expectations` are copied from the runner log and never rebuilt.
- `exchange_refs.entry_order` plus `market` is the idempotency key for `sync-pilot`.

## Domain terms

| Term | Meaning in this code |
|---|---|
| Canonical instrument | Provider-independent id in `instruments.json` |
| Market | `crypto` or `cfd` |
| Provider | Registry entry with declared capabilities; data source and execution venue are separate roles |
| Dimension | Methodology lane: `wyckoff`, `ict`, `footprint`, `heatmap` |
| Runner method | Mechanical entry rule: `WYCKOFF-BOOK`, `ICT`, `COMBINED-BOOK` |
| Preset / mode | Selected dimension set; confluence mode SOLO, NORMAL, ENHANCED, STRICT |
| Setup | A qualifying condition: a pilot selection row, or a `setups.json` entry (`E5`, `H7`, `G9`) |
| Trading System | Versioned declaration of dependencies and account profile; a style system or a book |
| Book | Versioned list of setup components run per account |
| Horizon / style | `scalping` (15m), `day` (1H), `swing` (4H); CFD styles are prefixed `cfd-` |
| Dependency role | REQUIRED_FOR_DECISION, OPTIONAL_FOR_ANALYSIS, VISUALIZATION_ONLY, RESEARCH_ONLY |
| Account profile | Fund rules (limits, restrictions, failure actions) |
| Assignment | Time-bounded binding of account to system version |
| DRAIN / CLOSE / BLOCK | What a switch does with open positions |
| Quality state | FRESH, STALE, MISSING, PARTIAL, INVALID, UNKNOWN |
| Drill | Rehearsal order on a demo venue |
| Exposed period | History already used for selection; not valid as pristine OOS |
| dd3 | Drawdown throttle used by the book executor |
