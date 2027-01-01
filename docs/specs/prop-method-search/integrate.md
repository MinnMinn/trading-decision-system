---
decision: GO
---
## Checks
- CI: green, `tests` on pull request 10 (GitHub Actions run 53107913846, Windows)
- Migrations: none
- Flags: none; demo orders go out only for a method labelled ĐẠT while MT5 reports a demo account

## Rollback
1. `powershell -ExecutionPolicy Bypass -File ops\uninstall.ps1` stops the background task and removes it.
2. `.venv\Scripts\python -m propfinder close-all` if a demo position is open. Run it before step 1.
3. Revert the merge commit, which brings the old system back. No data step: `data/history` never changed.

## Post-release verification
- `.venv\Scripts\python -m propfinder status`: the search and the live part both say "đang chạy", and the number of trials grows within ten minutes.
- http://127.0.0.1:8787 opens and does not say "Mất tín hiệu".
