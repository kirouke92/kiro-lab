# KIRO LAB

**Crypto paper trading and reproducible backtests in Python.** Explore a ten-asset signal, trace simulated exits and check exactly what fees, slippage and timing did to each experiment.

[Strategy rules](FREEZE.md) · [Trade ledger](trades.csv) · [Full replay](replay.json) · [Data guide](DATA.md) · [Archive index](inventory.csv)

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

## Verify locally

Download the repository, open its directory and use CPython 3.12 on macOS or Linux. The following commands use only the standard library. No keys, exchange account, network requests or paid inference are needed.

```sh
python3.12 -B verify.py
python3.12 -B -m unittest discover -s . -p 'test_*.py'
```

The verifier checks file integrity, all 811 archive members, and the recorded digests and net totals of 3,385 simulated closes in 12 scenarios. The tests exercise signal inputs, the execution clock, persistence, stale data and restart behavior. Use Python 3.12 for the historical replay because floating-point summation differs across versions.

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

The most recent research package covers work through 22 December 2026 MYT. The later simulator summary is a point-in-time measurement. Full server-side ledgers after the research cut-off were unavailable. Raw market feeds and deployment configuration are excluded. Some archived utilities require their original inputs, optional dependencies or network access. The observer's optional collection mode requires a separate local service and is outside the offline quick start.

## Contributing and licensing

Report issues with the scenario, Python version and a minimal synthetic example. Do not include keys or private account information.

Original software is licensed under [MIT](LICENSE). Research results have separate conditions. Read [DATA.md](DATA.md) for source attribution, coverage and limitations.
