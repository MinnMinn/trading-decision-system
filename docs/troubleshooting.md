# Troubleshooting

What fails, what the code does, and where to look. Line numbers are as of 2027-01-01. Setup walkthrough (Vietnamese, partly stale, see Known concerns): [GETTING-STARTED.md](GETTING-STARTED.md).

Related: [security.md](security.md), [architecture.md](architecture.md), [configuration.md](configuration.md), [events.md](events.md), [data-model.md](data-model.md), [business-logic.md](business-logic.md), [api-contracts.md](api-contracts.md).

## Where logs and state live

| Component | Logs | State / switches |
|---|---|---|
| Pilot | `data/live/pilot-futures/log.jsonl`, `data/live/pilot-futures/loop.log` | `data/live/pilot-futures/state.json`, `data/live/pilot-futures/STOP` |
| Book executor | `data/live/accounts/<id>/events.jsonl`, `data/live/forward/cycle.log` | `data/live/accounts/<id>/state.json`, `data/live/accounts/<id>/STOP`, `data/live/forward/cycle.lock` |
| All executors | - | `data/live/STOP` |
| Scanner | `data/live/scan-loop.log`, `data/live/events.jsonl` | `data/live/.scan-loop.lock.d` |
| Headless model reads | `data/live/model-reads/<style>.<kind>.log`, run folders beside it | `.last-<kind>`, `.lock-<kind>` |
| Automation | history inside `docs/architecture/automation-config.json`; overflow `data/live/history-archive.automation.jsonl` | same file |
| MT5 bridge | responses under `data/live/mt5-bridge/` | `MT5_BRIDGE_SUBDIR` |

Read-only status commands: `python scripts/automation.py status`, `python scripts/automation.py history`, `python scripts/strategy-runner.py --report`. On macOS/Linux use `python3`.

## Failure modes

### Refusals and blocks

| Symptom | What the code does | Steps |
|---|---|---|
| `halt` record: automation config missing or unreadable | Tick refused (`scripts/strategy-runner.py:415-422`); no position or pending management that tick | Fix the JSON or restore it from git; then `status` |
| `halt`: master switch OFF / pilot layer disabled | Same early return | Check `status`; re-enable through `/automation` |
| `halt`: environment is REAL | Pilot is demo only | Set `/automation demo` |
| `halt`: environment unusable or incomplete | Names the missing keys | Complete `config/env.<env>`; for `keychain:` references check the credential store entry |
| `halt`: key-scope refusal | Withdrawal-enabled key, or unread scope in `real` (`scripts/execution_safety.py:136-154`) | Issue a key without withdrawal permission |
| `automation.py` exits 2 with `REFUSED` | Off-allowlist symbol, unsupported preset or dimension, unreadable or old-schema config; only a history row is added to the config | Read the message; exit 1 means a usage error |
| `event_precheck` record | Calendar unreadable or past `covers_through` (`scripts/event_risk.py:124-130`): new entries blocked for the tick, management continues (`scripts/strategy-runner.py:2043-2058`) | Commit a current event calendar snapshot (`docs/architecture/event-calendar.json`) |
| `account-rule` record | Account limit blocks entries; `HALT` writes the STOP file (`scripts/strategy-runner.py:1908-1921`) | Review limits and equity before clearing |
| `reconcile` record with symbols | Venue holds orders or positions the runner does not own; no new entries there | Inspect the venue; close or adopt by hand |
| `skip`: lots below `volume_min` / notional below minimum | Order not sent | Expected for small accounts or wide stops |
| `gtx_rejected` | Post-only limit would have taken liquidity; signal dropped | None |
| `rejected` with MT5 retcode | Bridge order refused by terminal or EA | Check Algo Trading is enabled and the EA attached |
| `refused`: bridge does not report a DEMO account | Book executor does nothing, including no management (`scripts/fvg_demo.py:266-270`) | Log the terminal into the demo account; open positions rely on venue SL/TP meanwhile |
| MT5 bridge exit 3 (timeout) | Command file deleted so it cannot run later | Open MT5, attach `integrations/mt5/OrderBridge.mq5`; verify with `python scripts/mt5-order-bridge.py check` |
| `MT5 bridge folder missing` | Connector refuses | Create the link to the terminal `Common\Files` folder; see [mt5-bridge.md](architecture/mt5-bridge.md) |

### Halts and errors

| Symptom | What the code does | Steps |
|---|---|---|
| 3 consecutive connector errors | `halt()` writes STOP, records `halted` (`scripts/strategy-runner.py:1891-1893`) | Find the cause in `log.jsonl`, then remove the STOP file |
| `UnprotectedPositionError` | Stop placement and emergency close both failed: hard halt | Go to the venue immediately and close or protect the position |
| `protection_failed_closed` | Stop failed, position closed at market | Check the venue shows it flat |
| `tp_placement_failed` | Position kept with stop only | Add a take-profit or manage by hand |
| `fill_risk_breach` | Disclosure only; position stays open | Review the fill |
| Market fill price unreadable | Raises after 5 polls; the position is not recorded in state (`scripts/strategy-runner.py:1445-1458`) | Check the venue for an unrecorded, unprotected position |
| `tick error` in `loop.log` | The loop carries on | Read the traceback above it |

### Processes and scheduling

| Symptom | Cause in code | Steps |
|---|---|---|
| Pilot loop exits at once | `data/live/pilot-futures/STOP` exists (`scripts/pilot-loop.sh:24`). This file is currently tracked in git, so a fresh checkout has it | Delete it deliberately, or `/automation on` with the pilot layer on |
| Pilot "NOT installed: a pilot loop is already running" | Duplicate guard (`scripts/automation.py:848-858`) | Stop that loop first |
| Scanner logs "disabled by /automation" | Layer or master switch off | `status` |
| Scanner skips runs | Another run holds the lock; stale after 5 minutes (`scripts/scan-loop.sh:49-51`) | Wait, or remove the lock directory if no scanner runs |
| `skipped: another cycle holds the lock` | Book cycle lock, taken over after 15 minutes | Check for a hung process |
| `claude binary not found` | `scripts/model-read.sh` searches an nvm path, then `PATH` | Set `CLAUDE_BIN` |
| Windows tasks not running | Tasks live under `\TradingDecisionSystem\`; the forward task is "TYME Forward Cycle" and runs for the logged-on user only | Check Task Scheduler and that the PC is awake |
| `status` cannot tell whether a pilot runs (Windows) | `pilot_pids` returns unknown and the caller fails closed (`scripts/win_services.py:94`) | Check processes by hand |

## Playbooks

**Emergency stop (all executors).**

1. Create `data/live/STOP` and `data/live/pilot-futures/STOP`.
2. Run `/automation off`. It does not stop the book executor; step 1 does. To stop the schedule too, disable the forward task (Windows Task Scheduler) or unload `com.tyme.trading.forward` (launchd).
3. Cancel resting orders. The loop exits on STOP and the book executor does not cancel pending orders on STOP. Use `python scripts/strategy-runner.py --flatten` (cancels pending entries **and closes positions**) or cancel at the venue.
4. Check the venue and the MT5 terminal directly. State files can lag.

**Resume after a halt.**

1. Read the `why` in the `halt` record.
2. Compare venue positions and orders with `--report`.
3. Only then remove the STOP file. Do not use `/automation on` as a shortcut before reviewing: it removes the pilot STOP file.

**Tick crashed between order and state write.** Neither executor writes an intent record before sending. Compare venue orders with `state.json`. The pilot flags unknown symbols at reconcile; the book executor has no reconcile step.

## Known concerns / tech debt

### Order and position safety

| Concern | Evidence |
|---|---|
| STOP under the loop never reaches the runner's cancel branch, so resting entries stay live and can fill with no stop | `scripts/pilot-loop.sh:24`, `scripts/strategy-runner.py:1853-1859`, `scripts/automation.py:884-909` |
| A gate refusal returns before position and pending management | `scripts/strategy-runner.py:1860-1862` |
| `/automation off` does not cover the book executor | No forward or `data/live/STOP` reference in `scripts/automation.py` |
| Book executor writes state only at the end of a tick and has no reconcile | `scripts/fvg_demo.py:267-320` |
| A manual `fvg_demo.py tick` is not covered by the cycle lock | `scripts/forward_cycle.py:43-58` |
| The one registered account has `login_ref` null, so the wrong-terminal check is skipped | `docs/architecture/accounts.json`, `scripts/fvg_demo.py:455-465` |
| Pilot `state.json` is written non-atomically and loaded without error handling | `scripts/strategy-runner.py:531-562` |
| `/automation on` clears a sticky halt by deleting STOP | `scripts/automation.py:868-871` |

### Gates and configuration

| Concern | Evidence |
|---|---|
| `TRADING_ENV` overrides the configured environment; the `real` refusal reads the config only | `scripts/trading_env.py:97-105`, `scripts/strategy-runner.py:415-430` |
| No testnet host pin | `scripts/binance-futures-testnet-order.sh:39` |
| Spot connector has no allowlist or risk check; confirmation is prompt-level | `scripts/binance-testnet-order.sh`, `.claude/commands/execute.md` |
| Config lock does not span load-modify-save: concurrent writers can lose an update | `scripts/automation.py:412-432` |
| Threat model says not to re-enable `layers.pilot` before re-derivation; presets enable every layer | [security/2026-09-11-top5-pilot.md](security/2026-09-11-top5-pilot.md), `scripts/automation.py:1021-1030` |
| Method filter fails open on a config read error (unreachable from the gated live path) | `scripts/strategy-runner.py:458-475` |
| The event calendar expired: `covers_through` is 2026-12-31T23:59:59Z, so from 2027-01-01 it is stale and new entries that consult it fail safe until a new snapshot is committed | `docs/architecture/event-calendar.json:10`, `scripts/event_risk.py:124-130` |

### Platform drift (Windows vs macOS)

| Concern | Evidence |
|---|---|
| launchd plists hard-code one user's macOS paths | `integrations/launchd/` |
| Guide gives only macOS `security` commands for secrets | `docs/GETTING-STARTED.md:58-62` |
| Guide states a 3 % ceiling; the configured source is `risk-config.json` (1 %) | `docs/GETTING-STARTED.md:181` |
| Guide and `automation.py` messages describe launchd and `tail -f` | `docs/GETTING-STARTED.md:102-108`, `scripts/automation.py` |
| Shell scripts and hooks call `python3`, which may not exist on Windows | `scripts/pilot-loop.sh:22`, `scripts/session-safety-rules.sh` |
| Old macOS-only secret reader still present; env template points to it and to `chmod 600` | `scripts/get-secret.sh`, `config/env.example` |
| Several logs and state files are opened without `encoding`; the runner writes non-ASCII text, so a run without `PYTHONUTF8=1` can fail on a legacy code page (inferred, not reproduced) | `scripts/strategy-runner.py:343`, `scripts/fvg_demo.py:195`, `scripts/win_services.py:175` |
| Citation test excludes historical folders by forward-slash prefix, which likely does not match Windows paths (inferred) | `scripts/tests/test_doc_citations.py:81-85` |

### Tests, TODOs, dependencies, CI

| Concern | Evidence |
|---|---|
| No test references `win_services` | search of `scripts/tests/` |
| `forward_cycle` is referenced only by the registry test | `scripts/tests/test_registry.py` |
| No `TODO`/`FIXME` clusters found in `scripts/` and `integrations/` code (vendor excluded) | search on 2027-01-01 |
| Very large, central files | `scripts/strategy-runner.py` (2477 lines), `scripts/automation.py` (1594), `scripts/method-panel.py` (1103) |
| No dependency manifest or lockfile; runtime relies on `curl`, `jq`, bash, Python, MetaTrader, Bookmap | repository root |
| Actions pinned by tag; two workflows have a `contents: write` job that pushes branches | `.github/workflows/prop-search.yml:180-199`, `.github/workflows/stability-full.yml:136-152` |
| EA symbol list is a hand-kept copy that needs recompiling | `integrations/mt5/OrderBridge.mq5:32` |
| Runtime state under `data/live/` is partly tracked in git, including a STOP file | `.gitignore`, `data/live/pilot-futures/STOP` |

## Gaps

- The test suite and scripts that touch venues were not run; behaviour here comes from reading source.
- Installed scheduled tasks, running processes and the MT5 bridge link on this machine were not inspected. `data/live/mt5-bridge` is absent in this checkout.
- Venue behaviour for orders left resting after STOP was not exercised.
- Log and state paths above are runtime files; several do not exist in this checkout.
