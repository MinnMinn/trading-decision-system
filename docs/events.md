# Events, records and file hand-offs

There is no message broker: components communicate through files, one named pipe and schedulers. Paths are relative to the repository root. Related: [api-contracts.md](api-contracts.md), [data-model.md](data-model.md), [configuration.md](configuration.md).

## Triggers

| Trigger | Schedule | Runs | Installed by |
|---|---|---|---|
| Windows task `TYME Forward Cycle` | 5 min | `scripts/forward_cycle.py` | `integrations/windows/install-forward-task.ps1` |
| launchd `com.tyme.trading.forward` | 300 s | `forward_cycle.py` | manual, see the plist |
| launchd `com.tyme.trading.scanner` | 60 s | `scripts/scan-loop.sh` | `automation.py on` |
| launchd `com.tyme.trading.pilot.futures` | keep-alive | `scripts/pilot-loop.sh` | `automation.py on` |
| Windows tasks under `\TradingDecisionSystem\` | scanner 1 min; pilot 5 min and at logon | `scripts/win_services.py` | `automation.py on` |
| `scan-loop.sh` passes | 15m at :01/:16/:31/:46; 1H at :02; 4H at :03 every 4th hour | fetch or MT5 sync, then `ict-scan.py`, then `model-read.sh` | scanner |
| Daily full read | once, 07:30-07:59Z window | `model-read.sh <style> full` | scanner |
| Claude session cron `publish-tick` | `*/5` | build and publish pages | `/automation on` from `integrations/crons/` |
| Claude session cron `journal-publish` | `7,22,37,52` | publish journal page | same |
| Claude session cron `method-switch` | `3-58/5` | apply panel requests | same |
| Claude hook `SessionStart` | session start | `scripts/session-safety-rules.sh` | `.claude/settings.json` |
| Claude hook `Stop` | turn end | journal reminder message | `.claude/settings.json` |

The launchd plists hard-code one macOS repository path; edit before use elsewhere.

## CI workflows (`.github/workflows/`)

| Workflow | Trigger | Produces |
|---|---|---|
| `fund-search.yml` | manual | scan and cell artifacts, merged report |
| `fund-search-benchmark.yml` | manual | runner benchmark artifact |
| `prop-search.yml` | push (filtered), manual | artifacts; results branch `research-results/prop-search/<run>-<attempt>` |
| `stability-full.yml` | push (filtered), manual | artifacts; results branch `research-results/<run>-<attempt>` |

## Market-data hand-offs

| File | Payload | Producer | Consumer |
|---|---|---|---|
| `data/live/market-data/ohlcv.<SYM>.<TF>.json` | candles, `last_updated`, `_source` | `fetch-binance-klines.sh` | `ict-scan.py`, page builders, commands |
| `data/live/candles-cache/ohlcv.*.json` | same, runner-private | same script with `KLINES_OUT_DIR` | `strategy-runner.py` |
| `data/live/mt5-bridge/ohlcv.*.server.json` | candles in broker server time | `ExportOHLCV.mq5` | `mt5_time.py sync` |
| `data/live/mt5-bridge/ohlcv.*.json` | candles in UTC | `mt5_time.py sync` | runner, scanner, builders, `fvg_demo.py` |
| `data/live/forward/bars/` | rolling 5m store | `research/fvg_forward.py accumulate` | `fvg_forward.py`, `fvg_demo.py` |
| `data/live/feed-health.json` | per-series poll state | `feed_health.py` (called by the runner) | runner |

## Order-path files

| File | Payload | Producer | Consumer |
|---|---|---|---|
| `<bridge>/cmd-<id>.json` (temp then rename) | order command | `mt5-order-bridge.py` | `OrderBridge.mq5`, deletes it |
| `<bridge>/res-<id>.json` | result | `OrderBridge.mq5` | `mt5-order-bridge.py`, deletes it |
| `<bridge>/state.json`, `symbols.json` | account, positions, orders; contract specs | `OrderBridge.mq5` | `mt5-order-bridge.py` |
| `data/live/key-scope.json` | key withdrawal scope | `binance-testnet-order.sh api-restrictions` | `execution_safety.py` |
| `data/live/exposure.json` | cross-account exposure ledger | `exposure.py` (no script imports it) | `exposure.py` |

## Runtime state and append-only logs

| File | Record / summary | Producer | Consumer |
|---|---|---|---|
| `data/live/pilot-futures/pilot-selection-state.json` | positions, pending orders, counters | `strategy-runner.py` | runner, `method-panel.py` |
| `data/live/pilot-futures/pilot-selection-log.jsonl` (crypto), `pilot-selection-mt5-log.jsonl` (CFD) | `{t, kind, account?, ...}` | `strategy-runner.py` | `journal.py`, `journal_render.py`, `outcomes.py` |
| `data/live/pilot-futures/loop.log` | loop text | `pilot-loop.sh` | `automation.py`, operator |
| `data/live/accounts/<id>/state.json`, `events.jsonl` | `{kind, at, ...}` | `fvg_demo.py` | `fvg_demo.py status` |
| `data/live/forward/fvg-paper.jsonl` | paper signal and outcome; **`resolve` rewrites the file** | `fvg_forward.py` | `fvg_forward.py status` |
| `data/live/forward/cycle.log` | `OK`, `EXIT`, `FAIL` per step | `forward_cycle.py` | operator |
| `data/live/latency/<day>.jsonl` | latency stamps ([latency-model.json](architecture/latency-model.json)) | `latency.py` | `latency.py` |
| `data/live/events.jsonl` | `{t, style, symbol, kind, time, ...}` | `scan-loop.sh` | `scalping-events-since.py` |
| `data/live/events/wyckoff-events.jsonl` | events called by the full read | `event-ledger.py append` | `event-ledger.py measure` |
| `data/live/scan-loop.log` | trimmed to 2000 lines past 5000 | `scan-loop.sh` | operator |

With `--account ID`, `strategy-runner.py` moves its state, logs and STOP file under `data/live/accounts/<id>/`.

### Record kinds

| Log | `kind` values |
|---|---|
| Runner | `signal`, `entry`, `exit`, `skip`, `rejected`, `limit_placed`, `limit_expired`, `gtx_rejected`, `breakeven`, `halt`, `error`, `note`, `reconcile`, `event_precheck`, `event_cancel_pending`, `stop_cancel_pending`, `flatten_cancel`, `preset_filtered`, `unscannable_tf`, `unknown_event_disclosed`, `feed_health`, `feed_recovered`, `fill_revalidate_error`, `fill_risk_breach`, `protection_failed_closed`, `tp_placement_failed`, `dry_run_*`, `drill_start`, `drill_refused` |
| `fvg_demo` | `limit_placed`, `filled`, `closed`, `time_exit`, `expired`, `wait`, `skip`, `blocked`, `throttled`, `no_entries`, `refused`, `rejected`, `error`, `cancel_on_switch`, `close_on_switch`, `migrated` |

## Analysis and publishing hand-offs

| File | Producer | Consumer |
|---|---|---|
| `data/live/scan-state.<style>.json` (seen events) | `ict-scan.py` | `ict-scan.py` |
| `data/live/prelim/<style>.facts.json`, `.meta.json`, `<style>.<SYM>.html` | `ict-scan.py` | model read, builder, `publish-plan.py` |
| `data/live/anchors.<style>.json` | full model read | `ict-scan.py`, `check-narrative.py` |
| `data/live/prelim/<style>.<SYM>.model.html` | local model read | `build-artifact.py`, `publish-plan.py` |
| `data/live/narrative/<style>.json` | full model read | `check-narrative.py`, builder, `event-ledger.py` |
| `data/live/model-reads/<style>/` | `model-read.sh` | operator |
| `data/live/.published-<style>` | `publish-plan.py --mark` | `publish-plan.py` |
| `trades/<id>.md` | journal skill, `journal.py` | `journal.py index` |
| `trades/index.jsonl` (derived) | `journal.py index` | edge log, mistake DB, builders, `outcomes.py` |
| Panel `db`: `control/request.<market>` | viewer tap on the method panel | `method-switch` cron (untrusted input) |
| Panel `db`: `control/applied.<market>`, `control/heartbeat` | `method-switch` cron | panel |

## Kill switches

| File | Scope |
|---|---|
| `data/live/STOP` | every account (runner and `fvg_demo.py`) |
| `data/live/pilot-futures/STOP` | house pilot |
| `data/live/accounts/<id>/STOP` | one account |
| `%LOCALAPPDATA%\tds-h1-recorder\stop-request` | Bookmap recorder (`--stop`) |

## Bookmap pipe and recorder records

Pipe `\\.\pipe\tds-bookmap-recorder-h1`, Java add-on to `bookmap_recorder.py`. Frame types (HELLO, DEPTH, TRADE, TIME, MODE, CONNECTION, HEARTBEAT, GAP, SNAPSHOT_END, CHECKPOINT_*, ADDON_STOP), file layout and note types: [contracts/bookmap-recorder-frames.md](contracts/bookmap-recorder-frames.md).

| File | Content | Producer |
|---|---|---|
| `<recordings_root>/<run>/*.bmrec` | hourly frames and notes, read-only once closed | `bookmap_store.py` |
| `<run>/manifest.jsonl` | run, session, file-close, gap and security records | recorder |
| `<run>/events.jsonl` | start/stop, client accept/reject, alerts, REST fetches, reconciliation | recorder |
| `<backup_root>/backup-log.jsonl` | backup results | `--backup` |
| `docs/research/bookmap-manifest-ledger.jsonl` | manifest hashes and deletions, to be committed | `--ledger-manifests`, `--record-deletion` |
| `docs/research/bookmap-exposure-log.jsonl` | human looks at a recorded week | `--log-exposure` |

The two `docs/research/` ledgers are not in the repository yet.

Alerts are records in `events.jsonl` (`PREFLIGHT_FAILED`, `TICK_GATE_ABORT`, `DISK_BELOW_FLOOR*`, `DEPTH_RECON_FAIL_STREAK`). No external notification channel exists in the source.
