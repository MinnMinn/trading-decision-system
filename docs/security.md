# Security

Living reference for the current security posture and the existing security rules. Source code is the authority; line numbers are as of 2027-01-01.

Related: [architecture.md](architecture.md), [business-logic.md](business-logic.md), [data-model.md](data-model.md), [api-contracts.md](api-contracts.md), [events.md](events.md), [configuration.md](configuration.md), [troubleshooting.md](troubleshooting.md).

## Posture

### Secrets and credentials

| Topic | What the code does | Path |
|---|---|---|
| Env files | `config/env.demo`, `config/env.real`, `.env*`, `config/secrets*` are git-ignored; `config/env.example` is the template | `.gitignore` |
| References | `keychain:` values for `*_KEY`, `*_SECRET_KEY`, `*_PASSWORD` are resolved at load; failure yields an empty value | `scripts/trading_env.py:112-145` |
| Stores | macOS `security`, Windows Credential Manager, Linux `secret-tool` | `scripts/get_secret.py:44-120` |
| Futures connector | API key passed to curl on stdin; error messages cut the query string | `scripts/binance-futures-testnet-order.sh:64` |
| Key scope | A key recorded as withdrawal-enabled refuses everywhere; an unread scope refuses only in `real`. Record: `data/live/key-scope.json` | `scripts/execution_safety.py:114-163` |
| Where the scope gate runs | Only the pilot tick gate calls it; the connectors, `/execute` and the book executor do not | `scripts/strategy-runner.py:415-445` |

### Demo vs real gating

| Path | Gate | Limit of the gate |
|---|---|---|
| Pilot runner | Refuses when config `execution.environment` is `real`; no account profile is declared for `real` | Checks the config value, while `TRADING_ENV` overrides which env file is loaded (`scripts/trading_env.py:97-105`) |
| Account profiles | No rules for a venue/environment pair means no orders | `scripts/strategy-runner.py:209-218` |
| Futures and spot connectors | Use `BASE_URL` from the env file | No testnet-host pin: `scripts/binance-futures-testnet-order.sh:39`, `scripts/binance-testnet-order.sh:41` |
| MT5 | EA refuses non-demo (`InpDemoOnly`, `integrations/mt5/OrderBridge.mq5:217`); executor checks the bridge reports demo (`scripts/fvg_demo.py:267`) | Compiled EA input; editing the source needs recompile and re-attach |
| Account registry | `real_money` must be false | `scripts/registry.py:183-189` |
| `/automation real` | Refuses only when `config/env.real` is incomplete | No confirmation prompt: `scripts/automation.py:1059` |

### Human confirmation

| Path | Confirmation |
|---|---|
| `/execute` (spot, LONG only) | One confirmation, required by the command prompt only (`.claude/commands/execute.md`); the connector does not enforce it |
| Pilot and book executor | None per order by design; controlled by automation switch, account state and STOP files |

### Kill switches

| File | Stops | Does not do |
|---|---|---|
| `data/live/pilot-futures/STOP` | Pilot loop exits (`scripts/pilot-loop.sh:24`); a directly run tick cancels resting entries and leaves positions (`scripts/strategy-runner.py:1853-1859`) | Under the loop the runner is not invoked again, so resting entries are not cancelled. `/automation on` deletes the file when it installs the pilot (`scripts/automation.py:868-871`) |
| `data/live/STOP` (estate-wide) | New entries in the pilot and the book executor (`scripts/strategy-runner.py:333-335`, `scripts/fvg_demo.py:149-150`) | Not written by `/automation off` (writer: `scripts/automation.py:523`). Does not stop the pilot loop process |
| `data/live/accounts/<id>/STOP` | New entries for one account | Book executor keeps managing and does not cancel pending orders |
| `/automation off` | Writes the pilot STOP file, removes agents/tasks, stops keep-awake (`scripts/automation.py:884-909`) | Does not cancel orders or flatten; no reference to the book executor (`scripts/forward_cycle.py`) in `scripts/automation.py` |

### Allowlist and risk ceiling

| Control | Source | Enforced in |
|---|---|---|
| Instrument allowlist | `docs/architecture/instruments.json` | `scripts/binance-futures-testnet-order.sh:44-48`, `scripts/mt5-order-bridge.py:41`, `scripts/automation.py:1243-1284`; EA holds a hand-mirrored copy (`integrations/mt5/OrderBridge.mq5:32`) |
| Spot connector | none | No symbol or risk check found in `scripts/binance-testnet-order.sh`; relies on the `/execute` prompt |
| Risk per trade | `docs/architecture/risk-config.json` `max_risk_pct` | Read at `scripts/trading_env.py:35`; clamps at `scripts/trading_env.py:160`, `scripts/fvg_demo.py:105`; bash clamp in `scripts/trading-env.sh` |
| Portfolio/correlation ceiling | same file | `scripts/exposure.py`; no import of it found in the pilot runner or book executor |
| Leverage | account profile; connector cap 3 | `scripts/binance-futures-testnet-order.sh:40` |
| MT5 volume, SL/TP | EA | `integrations/mt5/OrderBridge.mq5:228-242` |

### Hooks

| Hook | Effect | Enforces |
|---|---|---|
| `SessionStart` | Prints safety rules via `scripts/session-safety-rules.sh` | Nothing (advisory text) |
| `Stop` | Reminder to run `/journal` | Nothing |

Configured in `.claude/settings.json`. No `PreToolUse` enforcement hook is configured there.

### File locking and atomic writes

| File | Lock | Atomic | Note |
|---|---|---|---|
| `automation-config.json` | yes (`fcntl`/`msvcrt`, `scripts/automation.py:82-96`) | yes | Lock covers the write only, not load-modify-save (`scripts/automation.py:412-432`) |
| Pilot `state.json` | no | no | `scripts/strategy-runner.py:560-562` |
| Book executor `state.json` | only via the cycle lock | yes | `scripts/fvg_demo.py:184-190`; cycle lock `scripts/forward_cycle.py:43-58` does not cover a manual tick |

### CI workflows

All are in `.github/workflows/`.

| Workflow | Triggers | Token permissions |
|---|---|---|
| `fund-search-benchmark.yml`, `fund-search.yml` | `workflow_dispatch` | `contents: read` |
| `prop-search.yml` | `push`, `workflow_dispatch` | `contents: read`; one job `contents: write` pushes to `research-results/...` (lines 180-199) |
| `stability-full.yml` | `push`, `workflow_dispatch` | `contents: read`; one job `contents: write` pushes to `research-results/...` (lines 136-152) |

Actions are pinned by major tag, not commit SHA. No secret-scanning or dependency-scanning workflow was found.

## Rule register

Status words describe what was found in code, not an audit verdict. "Partial" means part of the rule text is not met. Line references with no path repeat the path named in the row or table heading.

### Execution safety (CLAUDE.md section 51)

Rule ids live in [execution-safety.json](architecture/execution-safety.json); reader: `scripts/execution_safety.py:58-101`. Ids: `not_on_by_default`, `explicit_permission`, `human_confirmation`, `validate_before_execution`, `prefer_testnet`, `never_require_withdrawal`, `mainnet_not_assumed_safe`, `router_between`. The runtime refusal found is the key-scope one (`scripts/execution_safety.py:136-163`), covering `never_require_withdrawal` and `mainnet_not_assumed_safe`.

### PILOT: pilot runner and MT5 leg

Source: [security/2026-09-11-top5-pilot.md](security/2026-09-11-top5-pilot.md). The source marks several rules as retired pending re-derivation and says `layers.pilot` must not be re-enabled before that. Nothing in code enforces that statement; the `/automation` presets turn every layer on (`scripts/automation.py:1021-1030`). "Runner" below is `scripts/strategy-runner.py`.

| ID | Rule (short) | Enforcing code |
|---|---|---|
| PILOT-01 | Pin the environment twice, including host | Partial: refuses config `real` (runner 415-445); no host pin found |
| PILOT-02 | No silent env override | No enforcing code found; `TRADING_ENV` wins (`scripts/trading_env.py:97-105`) |
| PILOT-03 | Fail-secure automation gate every tick | `scripts/strategy-runner.py:415-445` |
| PILOT-04 | Profile exclusivity | Moot: second engine and profile switch deleted |
| PILOT-05 | Single-flight lock per account | No lock found in the runner; only duplicate-loop detection (`scripts/automation.py:504`) |
| PILOT-06 | Reconcile before new risk | `scripts/strategy-runner.py:2013-2041` |
| PILOT-07 | Client id on every order | `scripts/strategy-runner.py:1145`, `scripts/binance-futures-testnet-order.sh:168-169`; market orders send none to the futures venue |
| PILOT-08 | Profile flips gated and audited | Moot: subcommand deleted |
| PILOT-09 | GTX or nothing | `scripts/binance-futures-testnet-order.sh:168-169` |
| PILOT-10 | No position without a stop at end of tick | Partial: stop placed on detected fill (`scripts/strategy-runner.py:1551`); a limit filled between ticks is unprotected until then |
| PILOT-11 | Cancel is not proof of no fill | `scripts/strategy-runner.py:1667-1733` |
| PILOT-12 | Breakeven: new stop before cancel | `scripts/strategy-runner.py:1782` |
| PILOT-13 | End-of-tick invariant and repair | Partial: protective stop is part of opening, emergency close, halt (`scripts/strategy-runner.py:1531-1580`) |
| PILOT-14 | Cancel resting entries on expiry or halt | Partial: expiry and blackout yes (1667-1733); STOP under the loop no (see Kill switches) |
| PILOT-15 | Verify leverage and margin | Partial: both are set before entry (`scripts/strategy-runner.py:1366`); no read-back found |
| PILOT-16 | Size and bound after rounding | `scripts/strategy-runner.py:1223`, `scripts/strategy-runner.py:1268` |
| PILOT-17 | Closed candles only | `scripts/strategy-runner.py:694` |
| PILOT-18 | Stale-data halt | `scripts/strategy-runner.py:714` (refuses the series) |
| PILOT-19 | Runner never writes shared market data | Private candle cache (`scripts/strategy-runner.py:761`) |
| PILOT-20 | Clock-skew guard | No enforcing code found; `check` only prints skew (`scripts/binance-futures-testnet-order.sh:132`) |
| PILOT-21 | One action per bar, across restarts | Signal de-duplication by `seen` key (`scripts/strategy-runner.py:2120-2122`) |
| PILOT-22 | STOP: cancel entries, keep positions | Partial: `scripts/strategy-runner.py:1853-1859`; bypassed by `scripts/pilot-loop.sh:24` |
| PILOT-23 | Halts are sticky | `scripts/strategy-runner.py:1801-1805`; clearing is removing the STOP file, which `/automation on` also does |
| PILOT-24 | Classify errors, bound calls | Partial: 3-error halt and GTX rejection not counted (`scripts/strategy-runner.py:185`, `scripts/strategy-runner.py:1375`); no retry budget found |
| PILOT-25 | Blackout cancels resting orders | `scripts/strategy-runner.py:1667-1715`; window comes from config, not the rule's 30 minutes |
| PILOT-26 | Replay cannot reach the network | `replay()` reads history files; the chokepoint and usage error the rule names were not found |
| PILOT-27 | Default is not live | `scripts/strategy-runner.py:2415-2477` (`--live` off by default) |
| PILOT-28 | Keys stay inside the connector | Runner loads env with `resolve_secrets=False` (`scripts/strategy-runner.py:191-195`) |
| PILOT-29 | Scrub logs | No scrubber found; connector cuts the query string, runner truncates error text |
| PILOT-30 | Journal records true market and risk | Partial: no default risk value (`scripts/journal.py:149`) |
| PILOT-31 | Keep raw connector output out of trade files | Not traced to enforcing code |
| PILOT-32 | Record order intent before the POST | No enforcing code found |
| PILOT-33 | No new dependency | No enforcing code found; no manifest file exists |
| PILOT-34 | MT5 demo only at the venue | `integrations/mt5/OrderBridge.mq5:217`, `scripts/strategy-runner.py:636` |
| PILOT-35 | Allowlist twice (EA and connector) | `integrations/mt5/OrderBridge.mq5:32`, `scripts/mt5-order-bridge.py:41` |
| PILOT-36 | No unprotected pending fill | `integrations/mt5/OrderBridge.mq5:229` |
| PILOT-37 | No replay of stale commands | `scripts/mt5-order-bridge.py:71-100` |
| PILOT-38 | Lot cap | `integrations/mt5/OrderBridge.mq5:33`, `integrations/mt5/OrderBridge.mq5:228` |
| PILOT-39 | MT5 reconcile before new risk | `scripts/strategy-runner.py:2028-2040` |

### PANEL, CRON, CFG: method panel and applier

Source: [security/2026-09-12-method-panel.md](security/2026-09-12-method-panel.md). CRON rules are enforced by a prompt the model follows (`integrations/crons/method-switch.md`), not by code.

| ID | Rule (short) | Enforcing code |
|---|---|---|
| PANEL-01 | Control collection writable by owner only | `scripts/method-panel.py:45` |
| PANEL-02 | Sharing posture written and surfaced | `scripts/method-panel.py:47`, `scripts/method-panel.py:1057` |
| PANEL-03 | No db string rendered as markup | `scripts/method-panel.py:501`, `scripts/method-panel.py:615`, `scripts/method-panel.py:779` |
| PANEL-04 | Closed, minimal request document | `integrations/crons/method-switch.md` lines 56-70 |
| PANEL-05 | Client clock visibly untrusted | `scripts/method-panel.py:842-870` |
| PANEL-06 | Bounded db usage | `scripts/method-panel.py:533`, `scripts/method-panel.py:1064` |
| PANEL-07 | Stale-applier banner states the safe truth | `scripts/method-panel.py:1064` |
| PANEL-08 | Republish never widens access | `scripts/method-panel.py:39-45` |
| PANEL-09 | Generated checkbox list with real status | `scripts/method-panel.py:151`, `scripts/method-panel.py:421-423` |
| PANEL-10 | Request v2 is a closed three-key set | `scripts/method-panel.py:494` |
| PANEL-11 | Empty selection is explicit | `scripts/method-panel.py:433` |
| CRON-01 | Fail-secure gate, proceed only on exit 0 | `method-switch.md` lines 19-26; `scripts/automation.py:1286-1293` |
| CRON-02 | Only literal mutating commands | `method-switch.md` lines 89-106 |
| CRON-03 | db content is data | `method-switch.md` lines 76-88 |
| CRON-04 | Validate before acting | `method-switch.md` lines 56-70 |
| CRON-05 | Edge trigger cannot wedge; no ancient requests | `method-switch.md` lines 48-55 and 71-75 |
| CRON-06 | Read and write only named paths | `method-switch.md` lines 40-47, 87; `scripts/method-panel.py:533` |
| CRON-07 | Never echo untrusted content | `method-switch.md` (prompt instruction) |
| CRON-08 | Heartbeat unconditional | Partial: a gate-closed tick writes none (`method-switch.md` lines 120-128) |
| CRON-09 | Per-market cool-down | Closed as not required (source resolution log, superseded by CFG-07) |
| CRON-10 | Prompt not written to a world-writable directory | Partial: still falls back to `TMPDIR` or `/tmp` (`scripts/automation.py:928`) |
| CRON-11 | Validate the instrument array before argv | `method-switch.md` lines 56-70; re-checked at `scripts/automation.py:1251-1265` |
| CRON-12 | Session never computes the symbol diff | `method-switch.md` lines 98-106 |
| CRON-13 | Watermark advances only on full success | `method-switch.md` lines 108-119 |
| CFG-01 | Atomic, mutually exclusive config writes | Partial: `scripts/automation.py:412-432` |
| CFG-02 | Never overwrite an unreadable config | `scripts/automation.py:373-399` |
| CFG-03 | `allows master` fails closed | `scripts/automation.py:1286-1293` |
| CFG-04 | `method` validates independently | `scripts/automation.py:1137-1172` |
| CFG-05 | Sanitize audit strings on write | `scripts/automation.py:364-371`, `scripts/automation.py:401-403` |
| CFG-06 | Escape on display | `scripts/automation.py:1494-1495`, `scripts/automation.py:681-682` |
| CFG-07 | Audit trail survives eviction | `scripts/automation.py:405-410` |
| CFG-08 | Schema constrains audit strings | No enforcing code found; the schema has no `maxLength` or `pattern` |
| CFG-09 | Retry a transient config read | No enforcing code found (`scripts/strategy-runner.py:415-422`) |
| CFG-10 | `method` has the narrowest write scope | `scripts/automation.py:1168` |
| CFG-11 | `instrument set` is all-or-nothing | `scripts/automation.py:1243-1266` |
| CFG-12 | Batch re-validates independently | `scripts/automation.py:1251-1260` |
| CFG-13 | Canonical order, no-op records nothing | `scripts/automation.py:1268-1271` |
| CFG-14 | Empty set only when explicit | `scripts/automation.py:1251`, `scripts/automation.py:1279-1281` |
| CFG-15 | Never widen beyond `instruments.json` | `scripts/automation.py:1252-1258` |

### BMREC: Bookmap recorder, stage H1

Source: [security/2026-09-26-bookmap-recorder-h1.md](security/2026-09-26-bookmap-recorder-h1.md). Per-rule evidence and test names are in [BMREC-compliance.md](../integrations/bookmap/BMREC-compliance.md). Id 29 was reserved and not issued. Abbreviations: rec = `scripts/bookmap_recorder.py`, pipe = `scripts/bookmap_pipe.py`, store = `scripts/bookmap_store.py`, rest = `scripts/bookmap_rest.py`, add-on = `integrations/bookmap/`.

| ID | Rule (short) | Enforcing code |
|---|---|---|
| BMREC-01 | Bytecode allowlist check on the final jar | `integrations/bookmap/tools/allowlist_check.py` |
| BMREC-02 | One `getProvider()` site, admin listener only | same checker, `integrations/bookmap/allowlist.json` |
| BMREC-03 | No dynamic reach; only one pipe open | same checker |
| BMREC-04 | Check is tested, mandatory, pinned | `integrations/bookmap/build.py` |
| BMREC-05 | One-way pipe | pipe (`PIPE_ACCESS_INBOUND`), add-on allowlist |
| BMREC-06 | Admin callbacks become enumerated states | add-on `src/` (`ConnectionListener`) |
| BMREC-07 | Bookmap stays key-less | Owner attestation in the source; no code |
| BMREC-08 | Know what else runs in the JVM | store (`dir_inventory`); owner accepted third-party add-ons staying enabled |
| BMREC-09 | Nothing elevated | pipe and rec (`is_elevated`) |
| BMREC-10 | Bookmap version is identity | rec |
| BMREC-11 | Explicit pipe security | pipe |
| BMREC-12 | Squatted pipe name stops the recorder | pipe |
| BMREC-13 | Authenticate every client first | pipe, rec |
| BMREC-14 | Sessions are segments | rec; tests in `scripts/tests/test_h1_bookmap_recorder.py` |
| BMREC-15 | Frames validated, not deserialized | `scripts/bookmap_frames.py` |
| BMREC-16 | Bounded resources | store, rec |
| BMREC-17 | Bookmap never waits on the recorder | add-on `src/` |
| BMREC-18 | Recordings outside the worktree | store, rec |
| BMREC-19 | Recording-root ACL | pipe, store, rec |
| BMREC-20 | Per-record length and CRC, no silent repair | store |
| BMREC-21 | Manifest hashes committed before use | store, rec (`--ledger-manifests`) |
| BMREC-22 | Nothing identifying in headers or ledger | store, rec |
| BMREC-23 | Verified off-disk backup | rec (`--backup`); running it is an owner action |
| BMREC-24 | No automatic deletion | store, rec (`--record-deletion`) |
| BMREC-25 | Recorder event log | store, rec |
| BMREC-26 | One REST chokepoint, allowlisted, unsigned, TLS | rest |
| BMREC-27 | Recorder never touches secrets or orders | rec, rest |
| BMREC-28 | Rate budget | rest |
| BMREC-30 | Jar pin verified by the recorder | rec, `integrations/bookmap/addon-pin.json` |
| BMREC-31 | Dependency-free build | `integrations/bookmap/build.py` |
| BMREC-32 | Python dependencies (stdlib) | pipe uses `ctypes` |
| BMREC-33 | CI scanning | Deferred (H2); no enforcing code found |
| BMREC-34 | Add-on directories not writable by others | No code; recorded and accepted by owner |
| BMREC-35 | Logs carry no secrets or account text | rec; checked by the e2e test in `integrations/bookmap/test/` |
| BMREC-36 | One parser | Deferred (H2) |
| BMREC-37 | Security state gates live use | Deferred (H4); rec labels only |
| BMREC-38 | Execution never goes through Bookmap | Deferred (H4) |
| BMREC-39 | Fan-out inside Python | Deferred (H4) |

## Gaps

- Enforcement of `.claude` prompt-level controls depends on the model following them; there is no code check.
- GitHub repository settings (branch protection, default token permission, secret scanning) are not in the repository.
- OS file permissions on env files, the Bookmap recording root and the MT5 Common folder were not inspected.
- Whether the compiled EA attached in MetaTrader matches `OrderBridge.mq5` cannot be established from source.
- Secret files were not opened, so their contents and completeness are unverified.
