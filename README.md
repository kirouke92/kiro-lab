# KIRO LAB

**Crypto paper trading and reproducible backtests in Python.** Explore a ten-asset signal, trace simulated exits and check exactly what fees, slippage and timing did to each experiment.

[Strategy rules](FREEZE.md) · [Backtest trades](trades.csv) · [Paper ledger](paper-main.csv) · [Full replay](replay.json) · [Data guide](DATA.md) · [Archive index](inventory.csv)

## What happened in V2.9?

The S1 experiment checked whether adding a short side improved a momentum strategy. It needed three consecutive hourly moves in the same direction for BTC and ETH, agreement from at least six assets, and a move large enough to clear its assumed costs. Entry and exit decisions were separated from simulated fills.

The 730-day development replay used 2,000 simulated USDT per scenario and a maximum position size of 100 USDT. Both base cases lost money. Adding shorts did not improve the ending balance. V2.9 remained an experiment.

| Scenario | Mode | Closed | Net USDT | Hourly max drawdown |
|---|---|---:|---:|---:|
| Base | Long and short | 221 | −59.86 | 3.06% |
| Base | Long only | 184 | −59.73 | 3.06% |
| Double fees and triple slippage | Long and short | 109 | −59.93 | 3.03% |
| Two-hour delay | Long and short | 348 | −60.02 | 3.37% |

These runs reuse previously seen spot candles. Short positions are approximations. Order-book depth, actual funding and intrabar fills were unavailable for this replay. The results do not establish future performance or executable returns.

## Paper trading snapshot · 25 December 2026

The [main simulator](paper-main.csv) had 48 closed positions and two open positions. Its realized result was **−23.1726 simulated USDT**. The trend strategy closed 24 positions and the dip strategy closed 24. The two AI variants had no closes.

| Dataset | Closed positions | What to check |
|---|---:|---|
| [Main](paper-main.csv) | 48 | Net results, costs and exit reasons |
| [Fast](paper-fast.csv) | 80 | 76 rules trades and four fast trades |
| [Parallel experiments](paper-shadow.csv) | 168 | Separate controls and candidates across V2.4, V2.6, V2.7 and V2.8 |

[Book totals](paper-books.csv) give the breakdown by strategy. [Screening decisions](paper-screen.csv) cover 1,330 signals, including the 76 rules trades above. See the [field guide](DATA.md#paper-ledgers) before combining records. Parallel strategies reuse signals and may have identical fills. Keep them separate from the V2.9 backtests.

## Verify locally

Download the repository, open its directory and use CPython 3.12 on macOS or Linux. The following commands use only the standard library. No keys, exchange account, network requests or paid inference are needed.

```sh
python3.12 -B verify.py
python3.12 -B -m unittest discover -s . -p 'test_*.py'
```

The verifier checks file integrity, all 811 archive members, and the recorded digests and net totals of 3,385 simulated closes in 12 scenarios. It also reconciles paper closes, realized totals and signal counts by group. The tests exercise signal inputs, the execution clock, persistence, stale data and restart behavior. Use Python 3.12 for the historical replay because floating-point summation differs across versions.

## Explore the project

| Files | Purpose |
|---|---|
| [engine29.py](engine29.py) and [feed29.py](feed29.py) | Signal and input checks |
| [observer29.py](observer29.py) and [store29.py](store29.py) | Paper state transitions and persistence |
| [replay29.py](replay29.py) and [OBSERVATION.md](OBSERVATION.md) | Historical simulation and separately frozen observation protocol |
| [KIRO-Study.csv](KIRO-Study.csv) and [KIRO-AI-check.csv](KIRO-AI-check.csv) | 108 strategy comparisons and 24 AI-filter comparisons |
| [observed28.json](observed28.json) and [paper-summary.json](paper-summary.json) | Historical V2.8 observation and a main simulator snapshot from 25 December 2026, 15:51 MYT |
| [research-v1.zip](research-v1.zip) | Six early editions with a file map, model implementations and simulation outputs |
| [research-v2.zip](research-v2.zip) | Research through V2.9 S1, dated notes, stress tests and historical experiments |
| [solana-paper.zip](solana-paper.zip) | Separate Solana paper models and anonymized experimental results |

The most recent research package covers work through 22 December 2026 MYT. The later simulator summary is a point-in-time measurement. The separate paper ledgers were captured on 25 December 2026 after the earlier 15:51 MYT summary. The snapshots have different observation times. Raw market feeds and deployment configuration are excluded. Some archived utilities require their original inputs, optional dependencies or network access. The observer's optional collection mode requires a separate local service and is outside the offline quick start.

## Contributing and licensing

Report issues with the scenario, Python version and a minimal synthetic example. Do not include keys or private account information.

Original software is licensed under [MIT](LICENSE). Research results have separate conditions. Read [DATA.md](DATA.md) for source attribution, coverage and limitations.
