# Architecture

Living reference for this repository (one service). Source code is the authority; the design narrative is in [architecture/SYSTEM-DESIGN.md](architecture/SYSTEM-DESIGN.md), decisions in [adr/README.md](adr/README.md). Companion documents: [business-logic.md](business-logic.md), [data-model.md](data-model.md), [api-contracts.md](api-contracts.md), [events.md](events.md), [configuration.md](configuration.md), [security.md](security.md), [troubleshooting.md](troubleshooting.md).

Last updated: 2027-01-01

## 1. Shape of the system

| Aspect | Fact |
|---|---|
| Runtime | Python scripts and bash loops; no server, no HTTP API of its own |
| Persistence | JSON / JSONL / Markdown files; no database |
| Configuration | One JSON registry per concern in `docs/architecture/`, each with one reader script |
| Dependencies | Standard library, except `numpy` in some `scripts/research/` files and optional `playwright` / `node` in tests |
| Order paths | Pilot (`scripts/strategy-runner.py`), forward demo executor (`scripts/fvg_demo.py`), manual `/execute` (`.claude/commands/execute.md`, Binance Spot connector) |
| State at time of writing | `docs/architecture/pilot-selection.json` enables no setups; `docs/architecture/accounts.json` has `ftmo-demo-01` on `fvg-book` v2 |

## 2. C4 containers

Source: [diagrams/container.mmd](diagrams/container.mmd)

```mermaid
%% C4 container view (flowchart notation)
flowchart TB
  op([Owner / operator])
  subgraph ext[External]
    binance[(Binance REST<br/>public data + USDT-M / Spot)]
    mt5t[MetaTrader 5 terminal]
    bm[Bookmap desktop]
    gha[GitHub Actions]
    claude[Claude CLI / session]
    pages[Published artifact pages]
  end
  subgraph sys[trading-decision-system, one repository on one host]
    scanner[Scanner loop<br/>scan-loop.sh + ict-scan.py]
    pilot[Pilot loop<br/>pilot-loop.sh + strategy-runner.py]
    forward[Forward cycle<br/>forward_cycle.py + fvg_demo.py]
    model[Headless model reads<br/>model-read.sh]
    session[Claude commands, agents, skills<br/>.claude/]
    auto[Automation switch<br/>automation.py]
    research[Research and backtest CLIs]
    recorder[Bookmap recorder<br/>bookmap_recorder.py]
    reg[(JSON registries<br/>docs/architecture/)]
    files[(Runtime files<br/>data/, trades/)]
  end
  op --> auto
  op --> session
  auto --> scanner
  auto --> pilot
  scanner -->|klines| binance
  scanner -->|events, prelim| files
  scanner --> model
  model --> claude
  session --> claude
  claude --> pages
  pilot -->|orders, testnet| binance
  pilot -->|order bridge files| mt5t
  forward -->|demo orders via bridge files| mt5t
  mt5t -->|OHLCV export files| files
  scanner --- reg
  pilot --- reg
  forward --- reg
  pilot --- files
  forward --- files
  research --- files
  research --- reg
  gha --> research
  bm -->|named pipe, one way| recorder
  recorder -->|public data only| binance
```

## 3. C4 components (order paths)

Source: [diagrams/component.mmd](diagrams/component.mmd)

```mermaid
%% C4 component view: the two order paths and their shared gates
flowchart LR
  subgraph registries[Registry readers]
    ins[instruments.py]
    prov[providers.py]
    ts[trading_system.py]
    reg[registry.py]
    env[trading_env.py]
  end
  subgraph gates[Decision gates]
    norm[normalized.py + quality.py]
    ev[event_risk.py]
    ap[account_profile.py]
    rm[risk_model.py]
    order[decision_order.py]
    es[execution_safety.py]
  end
  subgraph analytics[Analytics]
    live[live_rules.py]
    scan[ict-scan.py]
    wy[wyckoff_rules.py]
    struct[structures.py]
    htf[htf_context.py]
  end
  sr[strategy-runner.py]
  fd[fvg_demo.py]
  ff[research/fvg_forward.py + edge_census.py]
  bsh[binance-futures-testnet-order.sh]
  mtb[mt5-order-bridge.py]
  ea[OrderBridge.mq5]
  sr --> norm
  sr --> live
  sr --> wy
  sr --> ev
  sr --> ap
  sr --> rm
  sr --> order
  sr --> es
  sr --> ts
  sr --> reg
  live --> scan
  live --> htf
  struct --> scan
  fd --> ff
  fd --> reg
  fd --> ev
  fd --> env
  fd --> prov
  sr --> prov
  sr --> ins
  reg --> ts
  reg --> ap
  reg --> ins
  reg --> prov
  sr --> bsh
  sr --> mtb
  fd --> mtb
  mtb --> ea
```

## 4. Data and decision flow

Source: [diagrams/decision-flow.mmd](diagrams/decision-flow.mmd)

```mermaid
%% Data and decision flow
flowchart TB
  subgraph data[Data]
    b[fetch-binance-klines.sh] --> c[(data/live JSON)]
    m[ExportOHLCV.mq5] --> t[mt5_time.py sync] --> c
  end
  subgraph pilot[Pilot: strategy-runner.py, per signal]
    c --> q[1-2 instrument, quality]
    q --> e3[3-5 event precheck, session, account]
    e3 --> s[6-10 method, evidence, setup, entry / HTF gate]
    s --> r[11-13 expectation, risk calc, risk check]
    r --> e14[14 final event check]
    e14 --> el[16 eligibility]
    el -->|no reason| x[17 place order]
    el -->|any reason| sk[log signal with decision_trace, skip]
  end
  subgraph fwd[Forward executor: fvg_demo.py, per account]
    c --> g[DEMO bridge, right terminal, STOP files]
    g --> mg[manage open positions first]
    mg --> d[fresh bars, no hole, event window, sizing]
    d --> o[limit or market via MT5 bridge]
  end
  subgraph research[Research path, never on the order path]
    h[(data/history)] --> bt[backtest-methods.py] --> st[stability-report.py] --> rk[rank-setups.py] --> ps[(pilot-selection.json)]
  end
  ps --> s
```

## 5. Where the key boundaries live

| Concern | Location | Notes |
|---|---|---|
| Canonical decision ordering | `docs/architecture/decision-order.json`, `scripts/decision_order.py:128` (`class Trace`) | 17 steps. Recording out of order raises; `verify()` refuses an order after a block. The pilot builds one trace per signal. Steps 8 and 15 are declared absent on the live and backtest paths |
| Which inputs may gate | `docs/architecture/trading-systems.json`, `scripts/trading_system.py` (`assert_may_gate`) | Only `REQUIRED_FOR_DECISION` may block |
| Live path | `scripts/strategy-runner.py:1848` (`def _tick(`), `scripts/fvg_demo.py:267` (`def tick(`) | Neither calls a model |
| Research path | `scripts/backtest-methods.py`, `fund-search.py`, `prop-search.py`, `improve-loop.py`, `scripts/research/` | Offline CLIs and GitHub workflows. The pilot imports the backtest engine and `wyckoff_rules.py` for parity; its only research output it consumes is `pilot-selection.json` |
| Off the hot path | `scripts/pilot-loop.sh` runs `journal.py all` detached; `scripts/scan-loop.sh` detaches `model-read.sh` | LLM use is `claude -p` in `scripts/model-read.sh` and interactive sessions |
| Backtest / live parity | `scripts/live_rules.py:67` (`def read_at(`) | Runs the live scanner rules over an exact trailing window |
| Provider boundary | `docs/architecture/providers.json`, `scripts/providers.py` | Connector paths come from the registry. Venue routing still branches on the venue name in `strategy-runner.py` |
| Data source vs execution venue | `providers.py` roles `market_data`, `analytics`, `aggregated_intelligence`, `execution` | Aggregated intelligence is fixtures under `mock/` |
| Instrument allowlist | `docs/architecture/instruments.json`, `scripts/instruments.py` | `execution` is a subset of `analysis`. The MT5 EA keeps a compiled copy (`InpAllowedSymbols`) |

The forward executor does **not** walk `decision_order.py`, `account_profile` gates or `execution_safety.py`. Its gates are listed in the `scripts/fvg_demo.py` module docstring: account and assignment state, STOP files, demo-account check, allowlist, risk ceiling, event window, bar freshness.

## 6. Deployment

Source: [diagrams/deployment.mmd](diagrams/deployment.mmd)

```mermaid
%% Deployment view
flowchart TB
  subgraph mac[macOS host: launchd]
    ls[com.tyme.trading.scanner<br/>every 60 s]
    lp[com.tyme.trading.pilot.futures<br/>KeepAlive]
    lf[com.tyme.trading.forward<br/>every 300 s, manual install]
    caf[caffeinate -dims]
  end
  subgraph win[Windows host: Task Scheduler]
    ws[scanner task<br/>every 1 min]
    wp[pilot keep-alive task<br/>every 5 min + logon]
    wf[TYME Forward Cycle<br/>every 5 min, install-forward-task.ps1]
    ka[keepawake process]
    mt5[MT5 terminal<br/>ExportOHLCV + OrderBridge EAs]
    bm[Bookmap + recorder add-on]
    rec[bookmap_recorder.py, manual]
  end
  subgraph sess[Open Claude session]
    cr[crons: publish-tick 5 min,<br/>journal-publish 15 min]
  end
  subgraph gh[GitHub hosted runners]
    wf1[fund-search, benchmark: dispatch]
    wf2[prop-search, stability-full:<br/>research branch push or dispatch]
  end
  ls --> scan[scan-loop.sh]
  ws --> scan
  scan --> mr[model-read.sh, detached claude -p]
  lp --> loop[pilot-loop.sh]
  wp --> loop
  lf --> fc[forward_cycle.py]
  wf --> fc
  fc --> mt5
  loop --> mt5
  bm --> rec
```

| Unit | Schedule | Installed by |
|---|---|---|
| Scanner | launchd every 60 s / Windows task every minute. `scan-loop.sh` runs 15m at minutes 01/16/31/46, 1H at :02, 4H at :03 every fourth hour | `/automation on` (`scripts/automation.py`, `scripts/win_services.py`) |
| Pilot loop | long-running; sleeps `strategy-runner.py --tick-seconds` | `/automation on` |
| Forward cycle | every 5 minutes | manual: `integrations/launchd/com.tyme.trading.forward.plist` or `integrations/windows/install-forward-task.ps1` |
| Headless model reads | after each scanner pass, rate-limited; daily full read 07:30-07:59 UTC | spawned by `scan-loop.sh`; prompts in `integrations/headless/` |
| Publish / journal crons | 5 / 15 minutes, only while a Claude session is open | `integrations/crons/` |
| MT5 EAs | attached to a chart by hand | `integrations/mt5/` |
| Bookmap recorder | manual, read-only, records outside the repository | [../integrations/bookmap/README.md](../integrations/bookmap/README.md) |
| GitHub workflows | `fund-search`, `fund-search-benchmark`: dispatch only. `prop-search` (`research-prop/**`), `stability-full` (`research-full/**`): push or dispatch | `.github/workflows/` |

Deployment caveats:
- The launchd plists hard-code `/Users/tungnguyen/TYME/Trading`.
- `/automation off` writes only the pilot's `data/live/pilot-futures/STOP`. It does not write `data/live/STOP` or remove the forward-cycle task, so the forward demo executor keeps running.
- No workflow runs the test suite.

## 7. Quality requirements (enforced or stated in code)

| Requirement | Value | Where |
|---|---|---|
| Per-trade risk ceiling | `max_risk_pct` = 0.01, unreadable value raises | `scripts/trading_env.py:69` |
| No real money on unattended paths | pilot refuses environment `real`; account registry refuses `real_money` | `scripts/strategy-runner.py:429`, `scripts/registry.py:183` |
| Futures leverage cap | 3 | `scripts/binance-futures-testnet-order.sh:40` |
| Point-in-time | decisions see bars up to `i` only | `scripts/live_rules.py:67`, `scripts/leakage.py` |
| Event risk fails closed | missing / stale calendar blocks new entries; default buffers 10 min before and after HIGH news | `scripts/event_risk.py:267`, `docs/architecture/event-calendar.json` |
| Stale or gapped bars | no new entry | `scripts/strategy-runner.py:714`, `scripts/fvg_demo.py:342` |
| Higher-timeframe gate fails closed | anything but an explicit pass blocks | `scripts/strategy-runner.py` (`_tick`) |
| Bad registry stops the process | validated at import | `scripts/providers.py:39`, `scripts/registry.py`, `scripts/decision_order.py:59` |
| No overlapping runs | lock files; forward cycle takes over after 15 min | `scripts/forward_cycle.py:43` |
| Latency | stages recorded (`scripts/latency.py`, `docs/architecture/latency-model.json`); no budget. Regression ceiling 2000 ms per stage | `scripts/tests/test_latency.py:325` |

No availability or throughput target is stated in code.

## 8. Module map

### `scripts/`

| Responsibility | Modules |
|---|---|
| Registry readers | `instruments.py`, `providers.py`, `methods.py`, `sessions.py`, `trading_system.py`, `registry.py`, `accounts.py`, `account_profile.py`, `i18n.py`, `policy.py`, `ui_contract.py`, `decision_order.py`, `trading_env.py` / `.sh`, `instruments.sh`, `sync-*.py` |
| Data and normalization | `fetch-binance-klines.sh`, `fetch-history*.py`, `import-mt5-history.py`, `import-ftmo-symbols.py`, `history_store.py`, `normalized.py`, `quality.py`, `pit.py`, `feed_health.py`, `mt5_time.py`, `broker_symbols.py`, `snapshot.py` |
| Analytics and methodology | `ict-scan.py`, `wyckoff_rules.py`, `structures.py`, `live_rules.py`, `htf_context.py`, `footprint.py`, `aggregated.py`, `evidence.py`, `expectation.py`, `expectation_producer.py`, `confluence.py`, `method_purity.py`, `setup_version.py` |
| Risk and safety | `risk_model.py`, `event_risk.py`, `execution_safety.py`, `exposure.py`, `dispatch_order.py`, `trader_constraints.py`, `latency.py`, `get_secret.py` |
| Execution | `strategy-runner.py`, `pilot-loop.sh`, `fvg_demo.py`, `forward_cycle.py`, `binance-futures-testnet-order.sh`, `binance-testnet-order.sh`, `mt5-order-bridge.py`, `mt5-bridge-check.sh` |
| Automation and hosting | `automation.py`, `win_services.py`, `scan-loop.sh`, `model-read.sh`, `cron-templates.py`, `publish-plan.py`, `scalping-events-since.py`, `local-eval-brief.py`, `session-safety-rules.sh` |
| Pages and narrative | `build-artifact.py`, `build-pit-page.py`, `chart.js`, `capture-charts.mjs`, `artifact_theme.py`, `method-panel.py`, `system-ranking.py`, `journal.py`, `journal_render.py`, `check-narrative.py`, `check-model-prose.py`, `numbers_guard.py`, `vendor/` |
| Backtest, selection, research | `backtest-methods.py`, `scan_cache.py`, `scan_many.py`, `isolated_pool.py`, `stability-report.py`, `rank-setups.py`, `selection_criteria.py`, `ranking.py`, `performance.py`, `real_costs.py`, `leakage.py`, `validation.py`, `versioning.py`, `research_validity.py`, `research_ledger.py`, `experiment.py`, `outcomes.py`, `improve-loop.py`, `fund-search.py`, `fund_stats.py`, `prop-search.py`, `diagnose-methods.py`, `measure-spring-ict.py`, `event-ledger.py`, `asia-session-eval.py`, `adr.py`, `research/` |

### `integrations/`

| Directory | Content |
|---|---|
| `mt5/` | `ExportOHLCV.mq5`, `ExportHistory.mq5`, `ExportSymbolList.mq5`, `ExportSymbolSpec.mq5`, `OrderBridge.mq5` (demo-only, allowlisted, file protocol) |
| `bookmap/` | Java add-on (`src/tds/bookmap/recorder/`), reproducible build (`build.py`), pin and allowlist tools, e2e test |
| `launchd/`, `windows/` | Host scheduling |
| `headless/`, `crons/` | Prompts for headless and session-cron model runs |

### `.claude/`

| Kind | Items |
|---|---|
| Commands | `analyze`, `automation`, `bias`, `entry`, `execute`, `exit`, `improve`, `invalidate`, `journal`, `review`, `risk`, `status` |
| Agents | `structure-agent`, `flow-agent`, `liquidity-agent`, `risk-agent`, `learning-agent` |
| Skills | `wyckoff-skill`, `ict-skill`, `footprint-skill`, `heatmap-skill`, `risk-skill`, `journal-skill`, `learning-skill` |
| Hooks (`settings.json`) | SessionStart prints safety rules (`scripts/session-safety-rules.sh`); Stop reminds to journal a verdict |

Methodology knowledge read by skills lives in `knowledge/`.

## 9. Code conventions

Derived from source; no lint configuration is assumed.

| Topic | Convention | Example |
|---|---|---|
| Naming | Hyphenated file = CLI script, loaded by path when imported (`importlib.util.spec_from_file_location`). Underscored file = importable module | `scripts/forward_cycle.py` (`_mod`), `scripts/live_rules.py` |
| Module header | Docstring states the governing requirement, the reason, and usage; registry readers open with "THE reader for ..." | `scripts/providers.py` |
| Layering | `docs/architecture/*.json` -> one reader -> domain modules -> engines -> CLI and loops. `instruments.py` imports nothing from the repo, to prevent cycles | `scripts/providers.py` |
| Registry JSON | `_`-prefixed keys (`_why`, `_comment`) record rationale; `history` records changes | `docs/architecture/decision-order.json` |
| Error handling | Configuration faults raise at import (`RegistryError`, `ValueError`). Connectors signal by exit code (2 refused, 3 timeout in the MT5 bridge). Loops contain failures per step or per symbol and fail closed | `scripts/forward_cycle.py` (`_step`), `scripts/fvg_demo.py:333` (`def _isolated(`), `scripts/mt5-order-bridge.py` |
| Logging | No `logging` module. Append-only JSONL with timestamp, `kind` and account; plain text loop logs | `scripts/strategy-runner.py:338` (`def log(`) |
| Dependency injection | Function parameters with production defaults (`now`, `bridge`, `cfg`, paths, `event_blocked`); no container | `scripts/fvg_demo.py:267` (`def tick(`) |
| Module boundaries | Vendor calls only through connector scripts run as subprocesses; bash on Windows goes through Git Bash | `scripts/strategy-runner.py:348` (`def sh(`) |
| Paths and time | Paths from a computed `ROOT`; printable paths via `repo_rel`; UTC ISO-8601 with `Z` | `scripts/repo_paths.py` |
| Single writer | One script owns each mutable file, with lock + `os.replace` | `scripts/automation.py` |
| Language | Code and comments in English; some operator-facing log reasons and UI strings are Vietnamese | `scripts/strategy-runner.py` |

## 10. Test strategy

| Item | Fact |
|---|---|
| Framework | `unittest` (no `pytest` imports in tests) |
| Runner command | From `scripts/tests`, one module per invocation: `PYTHONPATH=.. python3 -W ignore -m unittest test_fvg_demo` (stated in many module docstrings). Whole suite, as recorded in `.goal/state.md`: `cd scripts/tests && python3 -m unittest discover -s . -p 'test_*.py'` |
| Layout | `scripts/tests/test_<subject>.py`, `fixtures/`, helpers `spec.py` (parses `CLAUDE.md`), `srcscan.py` (scans code without comments), `live_write_isolation.py`, `fresh_calendar.py` |
| Bookmap | `python integrations/bookmap/test/run_e2e.py` with `E2EHarness.java` (needs JDK, Bookmap libs, built jar); Python-side checks in `scripts/tests/test_h1_bookmap_recorder.py` |
| Naming | Classes and methods read as sentences, e.g. `TheRealPilotDirectoryIsNeverWritten` |
| Mocking | Hand-written fakes (`FakeBridge` in `test_fvg_demo.py`), `unittest.mock`, temp directories, env redirects `TRADING_TEST_PILOT_DIR` / `TRADING_TEST_LATENCY_DIR` |
| Coverage registry | `docs/architecture/test-coverage.json` maps 29 invariants and the adversarial cases to tests, all marked covered; `test_coverage.py` resolves the citations. No line-coverage tool was found |

The split is by technique; there are no separate unit / integration / e2e directories.

| Level | Examples |
|---|---|
| Unit (pure functions, synthetic bars) | `test_risk_model.py`, `test_quality.py`, `test_wyckoff_fidelity.py` |
| Invariant / drift (registries, source scans, spec parsing) | `test_providers.py`, `test_instruments_sync.py`, `test_one_system.py`, `test_doc_citations.py` |
| Integration (real modules, subprocesses, fakes at the venue) | `test_strategy_runner.py` (includes backtest parity), `test_fvg_demo.py`, `test_scan_loop.py` |
| End to end | `integrations/bookmap/test/run_e2e.py` only |

Gaps:
- No test references `win_services.py`, `artifact_theme.py`, `numbers_guard.py` (by name), `mt5-bridge-check.sh`, `capture-charts.mjs`, or many one-off files in `scripts/research/`.
- No test compiles or runs the MQL5 Expert Advisors; some tests read their source.
- No end-to-end test against a live venue or terminal.
- No CI job runs the tests.
- Some tests skip without `CLAUDE.md`, `node`, or a git checkout; `test_method_panel.py` imports `playwright` for browser checks.

## 11. Known divergences from existing documents

| Document statement | Code |
|---|---|
| [SYSTEM-DESIGN.md](architecture/SYSTEM-DESIGN.md) section 1: nothing refuses mainnet on policy grounds | The pilot refuses `real` (`scripts/strategy-runner.py:429`) |
| Same section: two execution paths | `fvg_demo.py` is a third (the account table later in that document does mention it) |
| `scripts/automation.py` docstring: `off` stops everything | The forward cycle is outside the switch |
| `scripts/pilot-loop.sh` comment names `com.tyme.trading.pilot.plist` | The file is `integrations/launchd/com.tyme.trading.pilot.futures.plist` |
