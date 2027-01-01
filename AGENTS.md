# propfinder
A Python program for Windows that searches for trading methods, tests them against prop-firm rules, and trades the ones that pass on an MT5 demo account.

## Commands
- Install: `py -3.12 -m venv .venv`, then `.venv\Scripts\python -m pip install -e .[dev]`
- One test file: `.venv\Scripts\python -m pytest tests/test_gate.py`
- Everything that must be green: the command in `.aidlc.json`
- Run, status, stop: `.venv\Scripts\python -m propfinder` lists the commands
- Background task: `ops/install.ps1`, `ops/uninstall.ps1`

## Read first
- `docs/specs/prop-method-search/spec.md`: what it must do, and the security rules SEC-1 to SEC-9.
- `docs/specs/prop-method-search/plan.md`: why it is built this way.
- `propfinder/gate.py`, `splits.py`, `stats.py`, `funds.py`: what counts as evidence and the fund rules.
- `propfinder/engine.py` with `tests/reference_engine.py`: two independent engines that must agree.
- `propfinder/live/`: guards, brakes, news filter, orders. Read all of it before changing any of it.
- `propfinder/run.py`: which programs run, and how they hand files to each other in `data/state/`.

## Notes
- The machine this grew up on miscalculates now and then, so a passing result is always computed twice.
