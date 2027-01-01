# trading-decision-system
Python and bash scripts that scan crypto and CFD markets, evaluate trading setups, backtest and validate Trading Systems, and place demo/testnet orders through Binance and MetaTrader 5.

## Commands
- Test one module (from `scripts/tests`): `PYTHONPATH=.. python3 -W ignore -m unittest test_fvg_demo`
- Whole suite (from `scripts/tests`): `python3 -m unittest discover -s . -p 'test_*.py'`. No `.aidlc.json`, so no pinned verify command.
- Build: none for the scripts. Bookmap add-on: `integrations/bookmap/build.py`.
- Run: entry points and flags are in docs/api-contracts.md. Several place orders; read docs/security.md first.

## Read first
- docs/README.md: index and reading order.
- docs/architecture.md: structure, code conventions, test strategy.
- docs/business-logic.md: the domain flows, and what is not wired live.
- docs/data-model.md: entities, registries, persisted files, domain terms.
- docs/api-contracts.md: CLIs, provider APIs, bridges, refusal reasons.
- docs/events.md: triggers, hand-off files, logs, kill switches.
- docs/configuration.md: registries, environment variables, generated copies.
- docs/security.md: posture and active rules.
- docs/troubleshooting.md: failure modes and known concerns.
- scripts/structures.py: do not refactor without reading ADR-0009 (docs/adr/).
- scripts/mt5_time.py: do not refactor without reading ADR-0006.
- scripts/selection_criteria.py: do not refactor without reading ADR-0008.
- scripts/accounts.py: do not refactor without reading ADR-0010.

## Open work
- No spec uses the `docs/specs/<slug>/` lifecycle yet. docs/specs/2026-09-17-artifact-i18n-design.md states that its phase 2 is not built.

## Rules
- CLAUDE.md holds the project rules. There is no `.claude/rules/` folder.

## Notes
