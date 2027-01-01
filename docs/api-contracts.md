# API and interface contracts

Source code is authoritative. This repository has no HTTP server of its own: its interfaces are CLIs, Claude Code slash commands, outbound REST calls, a file bridge, a named pipe and files. Related: [architecture.md](architecture.md), [events.md](events.md), [configuration.md](configuration.md), [troubleshooting.md](troubleshooting.md).

## Authoritative contract sources

| Contract | Source |
|---|---|
| Bookmap pipe frames, recording files, recorder parameters | [contracts/bookmap-recorder-frames.md](contracts/bookmap-recorder-frames.md) |
| JSON schemas (automation config, trade file, narrative, confluence score, risk calculation, data validation status) | [architecture/schemas/](architecture/schemas/) |
| Market-data file shape, CoinGlass mock shape | [architecture/data-sources.md](architecture/data-sources.md) |
| MT5 file bridge install and notes | [architecture/mt5-bridge.md](architecture/mt5-bridge.md) |
| Providers, capabilities, adapters | [architecture/providers.json](architecture/providers.json) (reader `scripts/providers.py`) |

## Slash commands (`.claude/commands/`)

| Command | Arguments | Effect |
|---|---|---|
| `/analyze` | `<INSTRUMENT> [MODE] [mock]` | Full analysis to trade plan; never executes |
| `/bias` | `<INSTRUMENT> [mock]` | HTF bias only |
| `/entry` | `<INSTRUMENT> <level> [mock]` | Entry check on an identified setup |
| `/execute` | `<trade id>` | Places a **spot** order on the active environment after one human confirmation |
| `/exit`, `/invalidate` | `<trade id>` | Open-position check / invalidation check |
| `/journal` | `new` or `update <id>` | Write `trades/`, regenerate rollups |
| `/review` | `<id> <result> <exit price> [root_cause] [notes]` | Post-trade review |
| `/risk` | `<entry> <stop> [risk_pct] [--override-throttle "reason"]` | Position size, R:R, throttle override |
| `/status` | none | Data-source, position and rollup snapshot |
| `/improve` | `[focus]` | Improvement proposal; never applies it |
| `/automation` | see `scripts/automation.py` below | Power switch |

## Order and account CLIs

### `scripts/binance-testnet-order.sh` (spot)

| Verbs | Kind |
|---|---|
| `account`, `open-orders [SYM]`, `my-trades SYM [N]`, `order-status SYM ID` | signed read |
| `price SYM`, `filters SYM`, `round-qty SYM QTY`, `round-price SYM PRICE` | public read |
| `market-buy SYM QUOTE_QTY`, `market-buy-qty SYM QTY`, `market-sell-qty SYM QTY`, `oco-sell SYM QTY TP STOP STOP_LIMIT` | **order** |
| `cancel-order SYM ID`, `cancel-oco SYM LIST_ID` | cancel |
| `api-restrictions` | reads key withdrawal scope, writes `data/live/key-scope.json` |

### `scripts/binance-futures-testnet-order.sh` (USDT-M futures)

The file header lists every verb: `check`, reads, `set-margin-type`, `set-leverage`, `open-long|open-short[-limit]`, `stop-market`, `take-profit-market`, `close-position`, `order-status`, `cancel-order`, `cancel-all`.

- Orders are limited to the execution list in [architecture/instruments.json](architecture/instruments.json); leverage to `MAX_LEVERAGE` in the script.
- Both order scripts follow `TRADING_ENV` / `execution.environment`, so despite the names they reach **mainnet** when the environment is `real`.
- Exit codes: `1` request failed or usage; `2` refused (symbol, leverage, incomplete environment).

### `scripts/mt5-order-bridge.py`

`check`, `account`, `state`, `symbol SYM`, `limit SYM buy|sell LOTS PRICE SL TP [COMMENT]`, `market SYM buy|sell LOTS SL TP [COMMENT]`, `cancel T`, `modify T SL TP`, `close T`, `order-status T`, `position-status T`.

JSON on stdout. Exit `1` usage, `2` refused (allowlist, symbol map, bridge folder, missing snapshot), `3` EA timeout.

### Runners

| CLI | Subcommands / key flags | Exit |
|---|---|---|
| `scripts/strategy-runner.py` | `--live`, `--dry-run [--ignore-gate]`, `--account ID`, `--replay ID\|all`, `--report`, `--flatten`, `--list`, `--tick-seconds`, `--drill SETUP:SYMBOL:SIDE` | non-zero with message: unknown account, drill refused, test path redirect set |
| `scripts/fvg_demo.py` | `tick\|status [--account ID]` (MT5 demo only) | refusals are printed and logged |
| `scripts/forward_cycle.py` | none; runs MT5 time sync, paper log, then `fvg_demo` per account | `0`; step failures go to `cycle.log` |
| `scripts/pilot-loop.sh` | `[END_ISO]` | loops until end time or STOP |
| `scripts/accounts.py` | `list`, `status`, `validate`, `switch --account --to --reason [--policy] [--at]` | `2` refused |

### `scripts/automation.py` (single writer of `automation-config.json`)

`status [--json]`, `env`, `allows <layer> [style]`, `demo`, `real`, `on`, `off`, `market`, `timeframe`, `dimension`, `method`, `instrument`, `layer`, `pilot start|stop|status|adopt`, `history`. Mutations take `--who` and `--reason`.

Exit `0` applied or no-op, `1` usage, `2` refused.

## Data, analysis and publishing CLIs

| CLI | Arguments | Notes / exit |
|---|---|---|
| `fetch-binance-klines.sh` | `SYM TF [LIMIT]` | `1` on failure |
| `fetch-history.py` | `SYM TF BARS` | Binance history into `data/history/` |
| `fetch-history-cfd.py` | `[SYM...]` | Yahoo, research only |
| `mt5_time.py sync` | `--dir`, `--symbols` | server time to UTC |
| `mt5-bridge-check.sh` | `[SYM] [MAX_AGE_SEC]` | `1` unavailable or stale |
| `import-mt5-history.py` | `symbols... [--write] [--src-dir] [--allow-partial] [--allow-shrink]` | |
| `import-ftmo-symbols.py` | `--symbol-list [--out] [--apply]` | proposes registry additions |
| `ict-scan.py` | `--tf --n --style [--symbols] [--recent] [--state]` | `0` no new events, `3` new events |
| `scan-loop.sh` | `[all]` | one scanner pass |
| `model-read.sh` | `STYLE [local\|full]` | headless `claude -p`; `2` missing binary or prompt |
| `local-eval-brief.py` | `STYLE [--bars] [--symbols] [--snapshot-dir]` | |
| `check-model-prose.py` | `STYLE [--facts]` | `1` structure, `2` unknown numbers, `3` method purity |
| `check-narrative.py` | `STYLE [--narrative] [--facts] [--ctx-facts] [--snapshot-dir]` | `1` structure, `2` unknown numbers, `3` purity |
| `build-artifact.py` | `STYLE --out [--narrative] [--check-only] [--allow-impure]` | `1` no data, `2` purity |
| `build-pit-page.py` | `--symbol --tf --at --out [--method]` | |
| `publish-plan.py` | `--status`, `--mark STYLE [--url]` | |
| `method-panel.py` | `[--out] [--check-only]` | |
| `system-ranking.py` | `[--out-dir]` | |
| `journal.py` | `sync-pilot`, `review`, `index`, `views`, `stats`, `render`, `all` | |
| `event-ledger.py` | `append`, `measure` | |
| `cron-templates.py` | `list`, `render-all --scratchpad DIR`, `render NAME` | |
| `get_secret.py` | `SERVICE [ACCOUNT]` | secret on stdout |
| `capture-charts.mjs` | `PAGE OUTDIR [CHROME]` | drives headless Chrome over a local DevTools port |

## Research CLIs

| CLI | Subcommands / key flags |
|---|---|
| `backtest-methods.py` | `--symbols --tf --methods --min-rr --cost-profile --account --sessions --trader --json --out` |
| `stability-report.py` | `--symbols --tf --workers --scan-cache --scan-only --require-cached --list-scans` |
| `rank-setups.py` | `--select --criteria --crypto --cfd --require-stamped` |
| `fund-search.py` | `plan`, `declare`, `list-cells`, `list-scan-shards`, `scan`, `run`, `report` |
| `prop-search.py` | `plan`, `run`, `report`, `list-scans`, `fill-scan` |
| `improve-loop.py` | `--market --tf --symbols --method` |
| `diagnose-methods.py` | per-run subcommand, `batch`, `report` |
| `snapshot.py`, `measure-spring-ict.py`, `asia-session-eval.py` | symbol and timeframe filters |
| `scripts/research/*.py` | one study per script; each docstring names its pre-registration |

Registry readers and self-checks (print a report): `account_profile.py`, `adr.py`, `decision_order.py`, `evidence.py`, `execution_safety.py`, `experiment.py`, `feed_health.py`, `latency.py`, `methods.py`, `normalized.py`, `outcomes.py`, `performance.py`, `policy.py --review`, `providers.py`, `ranking.py`, `research_ledger.py`, `research_validity.py`, `risk_model.py`, `trader_constraints.py`, `trading_env.py`, `trading_system.py`, `ui_contract.py`, `validation.py`, `versioning.py`.

## Outbound provider APIs

| Host | Endpoints | Auth | Caller |
|---|---|---|---|
| `api.binance.com` (fixed) | `GET /api/v3/klines` | none | `fetch-binance-klines.sh`, `fetch-history.py` |
| Spot base URL (env) | `GET /api/v3/{exchangeInfo,ticker/price}` | none | `binance-testnet-order.sh` |
| Spot base URL (env) | `/api/v3/account`, `openOrders`, `myTrades`, `order` (GET/POST/DELETE), `order/oco`, `orderList` (DELETE), `/sapi/v1/account/apiRestrictions` | HMAC signed | `binance-testnet-order.sh` |
| Futures base URL (env) | `GET /fapi/v1/{ping,time,exchangeInfo,ticker/price,premiumIndex}` | none | `binance-futures-testnet-order.sh` |
| Futures base URL (env) | `/fapi/v2/{account,balance,positionRisk}`; `/fapi/v1/{openOrders,openAlgoOrders,userTrades,income,marginType,leverage,order,algoOrder,allOpenOrders,algoOpenOrders}` | HMAC signed | `binance-futures-testnet-order.sh` |
| `fapi.binance.com` (fixed) | `GET /fapi/v1/{depth,aggTrades,exchangeInfo,time}` | none | `bookmap_rest.py` (allowlisted hosts, paths, params; redirects refused) |
| `query1.finance.yahoo.com` | `GET /v8/finance/chart/{ticker}` | none | `fetch-history-cfd.py` |
| Claude CLI (`claude -p`) | model reads | local CLI login | `model-read.sh` |
| Claude Artifacts (incl. page `db`) | publish and read pages | session | `integrations/crons/*.md` |

- Published pages load Google Fonts (`scripts/artifact_theme.py`).
- CoinGlass: **no connector**; only fixtures in `mock/coinglass/`.

## MT5 bridges

| Bridge | Direction | Contract |
|---|---|---|
| `integrations/mt5/ExportOHLCV.mq5` | terminal to repo | `ohlcv.<SYM>.<TF>.server.json` in Common\Files (`data/live/mt5-bridge/`) |
| `ExportHistory.mq5`, `ExportSymbolList.mq5`, `ExportSymbolSpec.mq5` | terminal to repo | `history.*.json`, `symbollist.<server>.json`, `symbolspec.<SYM>.json` |
| `integrations/mt5/OrderBridge.mq5` | two-way | `<bridge>/cmd-<id>.json`, `res-<id>.json`, `state.json`, `symbols.json` |

OrderBridge command: flat JSON of strings with `id`, `action` (`ping`, `symbol`, `state`, `limit`, `market`, `cancel`, `modify`, `close`, `order_status`, `position_status`) and action fields. Response: `ok`, `retcode`, `comment` or result fields.

## Bookmap recorder

- Pipe: one-way, add-on to Python, no acknowledgements. Layouts are in the frames contract.
- `scripts/bookmap_recorder.py`: no flag runs the recorder; `--config`, `--stop`, `--preregister-holdout --seed --holdout-fraction`, `--log-exposure WEEK --reason`, `--verify-run`, `--backup`, `--ledger-manifests`, `--record-deletion FILE --reason`.
- Build: `integrations/bookmap/build.py [--update-pin]` (wrapper `build.ps1`).

## Error codes and refusal reasons

| Surface | Values |
|---|---|
| Recorder exit | `0` ok, `2` preflight, `3` pipe squatted or not creatable, `4` tick gate, `5` elevated process |
| Recorder client rejection | `CLIENT_IDENTITY_UNREADABLE`, `CLIENT_IMAGE_MISMATCH`, `CLIENT_LOGON_SESSION_MISMATCH`, `HELLO_TIMEOUT`, `HELLO_INVALID_*`, `HELLO_PIN_MISMATCH`, `HELLO_SEQ_NOT_1`, `NO_HELLO` |
| Recorder REST budget | `HALTED_418`, `BACKOFF_429`, `LIMIT_UNKNOWN`, `OWN_BUDGET`, `IP_HEADROOM` |
| Event risk (`event_risk.py`) | state `CLEAR`, `BLOCKED`, `UNAVAILABLE`; fail-safe `BLOCK_ENTRY`, `UNKNOWN`, `HUMAN_CONFIRMATION` |
| Data quality (`quality.py`) | states `FRESH`, `STALE`, `MISSING`, `PARTIAL`, `INVALID`, `UNKNOWN`; decisions `WAIT`, `NO_TRADE`, `BLOCK_ENTRY`, `UNKNOWN`, `HUMAN_CONFIRMATION` |
| Key scope (`execution_safety.py`) | `NO_WITHDRAWAL`, `WITHDRAWAL_ENABLED`, `UNKNOWN` |
