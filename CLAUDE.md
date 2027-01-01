# Trading: PropFinder

Finds trading methods that can pass prop-firm challenges, proves or rejects them, and follows the survivors on a demo account.

## Rules that never bend

1. **No real money.** No code path may send an order to an account that MT5 does not report as a demo. There is no switch for it.
2. **At most 1 % of equity at risk per trade**, and every order carries its stop.
3. **Nothing from the future.** A decision at time T uses only bars that had closed by T. Discovery, confirmation and sealed data never mix, and sealed data is opened once per method.
4. **Missing, stale or unknown data means no entry.** Never a guess, never a silent switch to another source.
5. **Every trial is counted**, including failures. The bar rises with the number of trials.
6. **The AI proposes, it does not decide.** It may combine tested blocks. It never edits a method that is being followed, never changes a limit and never places an order.
7. **Say what the evidence is.** Backtest, paper and demo results are always labelled as such. "ĐẠT" is given by `propfinder/gate.py` alone.
8. **No secrets, account numbers, balances or personal data** in the repository, in logs, or on a page.

## Working here

- Reply to the owner in Vietnamese, in plain words.
- A change to the engine, costs, data layers or gate makes old results incomparable: say so before doing it.
- `data/history/` is the price archive. Do not edit it.

@AGENTS.md
