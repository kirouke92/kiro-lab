# Sources, scope and attribution

The [MIT license](LICENSE) covers original KIRO LAB software. It does not relicense market data, research outputs, fitted material, linked publications, exchange marks or third-party software.

## Research data

The Binance-based results are non-commercial research adaptations of [Binance Vision](https://data.binance.vision/) historical spot data, credited to Binance. The transformations include synchronized windows, hypothetical order scheduling, simulated costs, position sizing and performance calculations. Use the adaptations under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) subject to the [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md). This also applies to data-derived artifacts within archives. Attribution does not imply endorsement. See [sources.csv](sources.csv) for the archive references and SHA-256 checks recorded during collection.

OKX-based experiments use paper execution measurements and statistical summaries. See the [OKX API agreement](https://www.okx.com/help/okx-api-agreement) before sourcing data. No license to redistribute exchange data is granted here. No raw exchange archives, live API credentials or complete quote databases are provided. Preserve third-party rights. For other original experimental results, no additional general-purpose data license is granted.

The Solana archive contains local paper experiments and numeric paper-only outcomes from an early [meme_traderv1](https://github.com/m3n4ce-dev/meme_traderv1/tree/cbb4cee1101921b97c687112eaab4368b3e39946) trial. That separate GPL project and its code are excluded. No raw wallet feeds, request logs or signing material are included.

## Data dictionary

- trades.csv contains 12 replays of overlapping historical periods. Group by scenario and mode. Direction is 1 for long and -1 for short. Times are Unix milliseconds. Profit and costs are simulated USDT. Net equals gross less fee, slippage and carry. The diagnostic run without the loss lock was ineligible. Do not add the runs together.
- replay.json records the settings, windows, cost sensitivity, monthly returns, drawdowns and per-run trade digests. A marked, open position can affect ending equity separately from completed trades.
- observed28.json records a separate historical paper observation with aggregated exit reasons. paper-summary.json is one later observation of the main simulator. These are distinct books and snapshots.
- KIRO-Study.csv and KIRO-AI-check.csv are normalized exports of the original comparisons. Their Chinese headers and missing cells are retained. Blank values do not imply zero.
- The older archives preserve research history. Some results include poor, inconclusive or rejected candidates. Each dated note describes its own time period. Earlier references to deployment and APIs are historical descriptions only. Some historical manifests, links, tests and setup instructions refer to omitted inputs or tools. Use inventory.csv for the actual archive contents.
- The v1 editions share identical files. Each row in editions.csv maps an edition and a relative path to its archived copy. The v2 tree preserves its dated folder layout. Sensitive paths and private links were removed, selected market snapshots were omitted or reduced, and identifying columns were removed from local experiments. Solana CSV exports lack asset identifiers and should not be joined by row number.

## Replaying from independently obtained inputs

The offline checks work without market downloads. For a new replay supply your own permitted gzip-compressed CSV as bars.csv.gz at the repository root. See replay29.history for validation. Use venue, ms and the suffixes _o, _h, _l, _c for each symbol in engine29.SYMS. Times are hourly UTC open times in milliseconds. This specific study expects Binance spot inputs, three warm-up hours and the full interval from 2024-12-01 inclusive through 2026-12-01 exclusive in Malaysia time. Run python3.12 -B replay29.py to print a new result. The strict --verify option compares the entire output, including the compressed source digest. Equivalent recompressed files can have different digests.

The archive is a fixed public snapshot. Live collection, scheduled processing, infrastructure setup and exchange execution are outside this release.
