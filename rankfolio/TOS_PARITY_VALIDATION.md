# Native TOS parity readiness — 2026-12-28

Production source remains unchanged. The read-only TOS-compatible comparison is live; the scanner source/model remains opt-in on this candidate branch.

The owner confirmed TOS regular-session-only / aggregations start at market open. Archived Schwab data at the MO screenshot's chart time (13:05 ET) yielded the following provisional comparison (native individual candle-close timestamps were not independently obtained):

| Frame | TOS displayed | Schwab-compatible | Delta |
|---|---:|---:|---:|
| 5M | 53.29 | 55.71 | 2.42 |
| 15M | 73.75 | 85.67 | 11.92 |
| 30M | 72.28 | 82.55 | 10.27 |
| 1H | 73.99 | 76.10 | 2.11 |
| 4H | 63.87 | unavailable | n/a |
| 1D | 66.82 | 66.82 | 0.00 |
| 1W | 72.53 | 72.53 | 0.00 |
| 1Mo | 77.75 | 77.75 | 0.00 |

NVDA screenshot 14:25 ET; daily 63.35, weekly 38.57 and monthly 32.74 also match. The 5m archive was last updated 14:07:50 ET and could not independently reproduce the later intraday screenshot.

Live scanner status: 162 symbols, 139 complete under existing feed. Schwab archive: 136 of 162 symbols have 5m and daily series; 10 of 162 5m archive rows were refreshed in the preceding 15 minutes; none has the 7800+ 5m bars ordinarily needed for 200 4H regular-session buckets from 5m input. Coverage and timing of extended direct API history remain unverified for the full universe.

The offline parity gate requires both native per-frame close timestamps and a Schwab shadow result (symbol included by the authorized caller). Run `python rankfolio/native_tos_parity_gate.py native.json preview.json`. Native JSON: symbol, session='regular', aggregation='market-open', frames[frame]={score,closeTime}. Preview JSON: existing Schwab grade comparison response plus symbol. All eight must be fresh and within one point for a pass. The gate never routes or grants trade permission. A separate full-universe authenticated shadow timing test is still required before activation.

No test live trades, no production source flip, no new production build in this validation round.
