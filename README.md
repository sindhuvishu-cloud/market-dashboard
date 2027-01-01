# Market Dashboard (automatic, free)

**https://sindhuvishu-cloud.github.io/market-dashboard/**

GitHub fetches NSE data on weekdays and updates the webpage: a full update at about 7 PM IST, and a delayed
option-chain snapshot every 30 minutes from 9:30 AM to 3 PM IST.

| Page | What it answers |
|---|---|
| Overview | Market bias with the evidence behind it, breadth, gainers and losers, sectors |
| Nifty and Bank Nifty | Candles, EMAs, RSI, MACD, Bollinger Bands, pivots, CPR, support and resistance |
| Option chain | OI, change in OI, PCR, max pain, IV, call and put writing, past snapshots |
| FII and DII | Futures and options positioning by participant; cash-market flows shown separately |
| F&O screener | Build-up type for every F&O stock, with filters |
| Sectors | Sector heatmap |
| Data health | Date, source and quality checks for every input |
| Old dashboard | The original page with its original rules, still updated daily |

## How it fits together

| Folder | Contents |
|---|---|
| `web/` | The webpage. **Edit this, not `docs/`**, which is rebuilt on every run |
| `marketlib/` | Downloads (`sources.py`) and calculations (`analytics.py`) |
| `data/<date>/` | Raw NSE files |
| `data/processed/` | Cleaned tables, plus `score_log.csv`, a record of each day's market score and its inputs |
| `docs/` | The published site |

To run it now: **Actions** → **Daily market data** → **Run workflow**.

On your own computer: `OFFLINE=1 python fetch_data.py` rebuilds the site from saved files, and
`python -m unittest discover tests` tests the calculations. Add `REBUILD=1` after changing a rule.

## Rules worth knowing

- Build-ups use the near-month contract. In the last 8 days before monthly expiry they use all expiries, because
  positions are moving to the next month.
- A stock that moves more than 15% in a day is marked *Verify* and gets no signal until you rule out a corporate action.
- Missing or out-of-date data is never counted as bullish or bearish.
- Implied volatility is calculated from option prices, assuming a 6.5% interest rate.
- The market-score weights are starting assumptions and have not been back-tested.

For personal analysis only, not investment advice.
