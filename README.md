# Daily Market Dashboard (automatic, free)

Every weekday at about 7 PM IST, GitHub fetches NSE end-of-day data and updates the webpage:
**https://YOUR-USERNAME.github.io/market-dashboard/**

The webpage shows the Nifty trend, PCR, support and resistance, sector ranking,
FII/DII index-futures positioning, and F&O stock build-ups (long/short build-up,
short covering, long unwinding).

Raw daily tables are saved in the `data/` folder, and `data/history.csv` keeps one summary row per day.

To run it now: **Actions** tab → **Daily market data** → **Run workflow**.
