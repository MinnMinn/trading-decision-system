# Configuration

"Critical" means a change can alter orders, risk, gating or recorded research. Values are not repeated here; read the file. Related: [security.md](security.md), [api-contracts.md](api-contracts.md), [business-logic.md](business-logic.md).

## Environment files (`config/`)

- Template: `config/env.example`. Real files `config/env.demo` and `config/env.real` are gitignored.
- Selection: `TRADING_ENV`, else `execution.environment` in `automation-config.json`, else `demo`.
- Loaders: `scripts/trading-env.sh` and `scripts/trading_env.py` (keep in step).
- A value `keychain:<service>[@<account>]` in a `*_KEY` or `*_PASSWORD` variable is resolved by `scripts/get_secret.py` (`get-secret.sh` is the older macOS-only reader).

| Variable | Default | Reader | Critical |
|---|---|---|---|
| `BINANCE_SPOT_BASE_URL`, `BINANCE_FUTURES_BASE_URL` | none, required | both loaders, order scripts | yes (demo vs real money) |
| `BINANCE_{SPOT,FUTURES}_{API_KEY,SECRET_KEY}` | `__FILL_ME__` refuses | order scripts | yes, secret |
| `TRADING_ENV_NAME` | environment name | `trading_env.py` | no |
| `PILOT_RISK_PCT` | loader fallback, clamped to `max_risk_pct` | loaders, `strategy-runner.py` | yes |
| `PILOT_MARKETS` | `futures` | `automation.py` | yes |
| `MT5_ACCOUNT_LOGIN` | empty; `--account` runs refuse without it | `strategy-runner.py` | yes |
| `MT5_BRIDGE_DIR`, `MT5_BRIDGE_MAX_AGE_MIN` | `data/live/mt5-bridge`, 30 | `automation.py` (status only) | no |
| `MT5_SERVER`, `MT5_PASSWORD`, `PILOT_MAX_OPEN`, `PILOT_MAX_TRADES_PER_DAY` | in template | **no reader found**; position caps come from `account-profiles.json` | no effect |

## Registries (`docs/architecture/`)

### Safety and gating

| File | Controls | Reader | Critical |
|---|---|---|---|
| [risk-config.json](architecture/risk-config.json) | `max_risk_pct` and other risk limits, loss throttle, costs, equity | `trading_env.py`, `risk_model.py`, runner, backtests | **yes (governed)** |
| [instruments.json](architecture/instruments.json) | analysis, execution, research and backtest allowlists | `instruments.py`, `instruments.sh` | **yes (governed)** |
| [accounts.json](architecture/accounts.json) | accounts, assignments, bridge channel, `login_ref` | `registry.py`, `accounts.py`, `fvg_demo.py` | yes |
| [account-profiles.json](architecture/account-profiles.json) | drawdown, position and entry caps, leverage | `account_profile.py` | yes |
| [trading-systems.json](architecture/trading-systems.json), [setups.json](architecture/setups.json) | systems, dependency classes, book versions | `trading_system.py`, `registry.py` | yes |
| [pilot-selection.json](architecture/pilot-selection.json) (written by `rank-setups.py`) | setups the runner may trade | `strategy-runner.py` | yes |
| [selection-criteria.json](architecture/selection-criteria.json) | pilot enablement gate | `selection_criteria.py` | yes |
| [automation-config.json](architecture/automation-config.json) (written by `automation.py`) | master switch, environment, markets, dimensions, timeframes, layers | `automation.py`, runner, scanner, loaders | yes |
| [event-calendar.json](architecture/event-calendar.json) | events, buffers, fail-safe, `covers_through` | `event_risk.py` | yes |
| [execution-safety.json](architecture/execution-safety.json) | key-scope refusal, dispatch order | `execution_safety.py`, `dispatch_order.py` | yes |
| [trader-constraints.json](architecture/trader-constraints.json) | tighten-only per-trader limits | `trader_constraints.py` | yes |
| [decision-order.json](architecture/decision-order.json) | canonical decision steps | `decision_order.py` | yes |

The calendar's `covers_through` is 2026-12-31. Past it, `event_risk.py` treats the calendar as unavailable and applies the fail-safe (new entries blocked).

### Analysis, research and presentation

| File | Reader | Critical |
|---|---|---|
| [analysis-params.json](architecture/analysis-params.json) (min R:R, method thresholds) | `wyckoff_rules.py`, `ict-scan.py`, `trading_env.py`, runner | yes |
| [methods.json](architecture/methods.json) | `methods.py` | yes |
| [sessions.json](architecture/sessions.json) | `sessions.py` | yes |
| [providers.json](architecture/providers.json) (adapters, capabilities, MT5 server and timezone) | `providers.py`, `mt5_time.py` | yes |
| [research-validity.json](architecture/research-validity.json), [research-ledger.json](architecture/research-ledger.json), [versioning.json](architecture/versioning.json), [experiments.json](architecture/experiments.json), [validation.json](architecture/validation.json) | same-named scripts (`research_validity.py` etc.) | research integrity |
| [fund-search-cells.json](architecture/fund-search-cells.json), [v-grid-ict.json](architecture/v-grid-ict.json), [v-grid-wyckoff.json](architecture/v-grid-wyckoff.json) | `fund-search.py`, `backtest-methods.py` | research integrity |
| [improve-candidates.json](architecture/improve-candidates.json) | `improve-loop.py` | no |
| [outcomes.json](architecture/outcomes.json), [performance-metrics.json](architecture/performance-metrics.json), [ranking.json](architecture/ranking.json), [latency-model.json](architecture/latency-model.json), [feed-health.json](architecture/feed-health.json), [policy.json](architecture/policy.json) | matching scripts (`outcomes.py`, `performance.py`, ...) | no |
| [test-coverage.json](architecture/test-coverage.json) | `policy.py` | no |
| [artifacts.json](architecture/artifacts.json) (written by `publish-plan.py`) | publish tick, `build-artifact.py` | no |
| [i18n.json](architecture/i18n.json), [ui-fields.json](architecture/ui-fields.json) | `i18n.py`, `ui_contract.py` | no |
| [book-baseline.json](architecture/book-baseline.json) | no script references it by filename | no |

Reader lists are the main ones, not exhaustive.

## Integration configuration

| File / setting | Default | Reader | Critical |
|---|---|---|---|
| `integrations/bookmap/recorder-config.json`: pipe, roots, pinned client, jar, holdout calendar, `rest_enabled` | in file | `bookmap_recorder.py` | yes (`recordings_root` refused inside a git worktree) |
| `integrations/bookmap/addon-pin.json` (written by `build.py --update-pin`) | committed | recorder | yes |
| `integrations/bookmap/allowlist.json` | committed | `tools/allowlist_check.py` | **yes (governed)** |
| `OrderBridge.mq5` inputs: `InpPollMs`, `InpMagic`, `InpAllowedSymbols`, `InpMaxLots`, `InpDemoOnly`, `InpBridgeDir` | in source | the EA; recompile to change | yes; symbol list is hand-mirrored from `instruments.json` |
| `ExportOHLCV.mq5` inputs, `ExportOHLCV.set`, `startup-ExportOHLCV.ini` | in files | the EA | no |
| Other export EA inputs (`InpSymbols`, `InpBars`, timeframe toggles) | in source | the EAs | no |
| `.claude/settings.json` (hooks, plugin) | committed | Claude Code | no |
| `scripts/binance-futures-testnet-order.sh` `MAX_LEVERAGE` | in script | itself | yes |

## Process environment variables

| Variable | Default | Reader | Critical |
|---|---|---|---|
| `TRADING_ENV` | unset | both loaders | **yes** (overrides the config environment) |
| `MT5_BRIDGE_SUBDIR` | `bridge` | `mt5-order-bridge.py`; set by runner and `fvg_demo.py` | yes (must match `InpBridgeDir`) |
| `MT5_BRIDGE_TIMEOUT` | 10 s | `mt5-order-bridge.py` | yes |
| `MT5_SYMBOL_MAP` | built-in map path; `none` disables | `mt5-order-bridge.py` | yes |
| name given by `login_ref` in `accounts.json` | none; refuses if unset | `fvg_demo.py` | yes |
| `KLINES_OUT_DIR` | `data/live/market-data` | `fetch-binance-klines.sh` | no |
| `PILOT_END` | +24 h; `never` under automation | `pilot-loop.sh` | yes |
| `PILOT_MARKET` | set by `automation.py` for the loop | set only | no |
| `AUTOMATION_ACTOR` (then `USER`) | `unknown` | `automation.py` | audit trail |
| `AUTOMATION_PILOT_DRYRUN`, `AUTOMATION_PILOT_PGREP_PATTERN`, `AUTOMATION_SCRATCHPAD` | unset | `automation.py` | test hooks |
| `TRADING_TEST_PILOT_DIR`, `TRADING_TEST_LATENCY_DIR` | unset | runner, `latency.py` | test only; live runs refuse if set |
| `BT_HISTORY_ROOT` | `data/history` | `history_store.py` | research integrity |
| `BT_COST_PROFILE` | unset | `backtest-methods.py` | research integrity |
| `FUND_SEARCH_{RECORDS_DIR,REPORT_PATH,GRID_DIR,DRIFT}` | repo paths / internal | `fund-search.py` | research |
| `PROP_SEARCH_{RECORDS_DIR,SCAN_CACHE,SKIPPED_PATH,REPORT_PATH}` | repo paths | `prop-search.py` | research |
| `MODEL_READ_{INTERVAL,MAX_TURNS,MODEL,FORCE}` | per kind, 40, `sonnet`, 0 | `model-read.sh` | no |
| `CLAUDE_BIN`, `CHROME` | auto-detected | `model-read.sh`, `capture-charts.mjs` | no |
| `TMPDIR` | `/tmp` | `local-eval-brief.py`, `automation.py` | no |
| `ProgramFiles`, `LOCALAPPDATA` | OS | recorder, `win_services.py` | no |
| `TDS_JDK_HOME`, `TDS_BOOKMAP_LIB`, `TDS_E2E_BASE` | paths in source | `build.py`, `test/run_e2e.py` | build only |

`scan-loop.sh` sets `AUTO_*` and `SCANWIN_*` internally from `automation.py`; they are not operator inputs.

## Feature switches

| Switch | Set by |
|---|---|
| Master, layers (scanner, local_read, pilot), market, timeframe, dimension, method preset, instrument | `/automation` |
| Environment demo / real | `/automation demo\|real`, hand edit, `TRADING_ENV` |
| STOP files | see [events.md](events.md#kill-switches) |
| Account state and assignment | `accounts.json`, `accounts.py switch` |

## Generated copies

| Command (`--check` or `--write`) | Source | Generates into |
|---|---|---|
| `scripts/sync-instruments.py` | `instruments.json` | instrument enums in the automation-config and trade-file schemas |
| `scripts/sync-methods.py` | `methods.json` | dimension and mode enums in the automation-config, narrative, trade-file and confluence-score schemas |
| `scripts/sync-sessions.py` | `sessions.json` | trade-file session enum; `SESSIONS` and `KZ_WEIGHT` in `scripts/chart.js` |

Other generated files: `trades/index.jsonl`, [edge-log/EDGE-LOG.md](edge-log/EDGE-LOG.md), [mistakes/MISTAKE-DB.md](mistakes/MISTAKE-DB.md) (`journal.py`); [adr/README.md](adr/README.md) index (`adr.py index`).
